#!/usr/bin/env python3
"""Robô do Confere Fornecedor.

Baixa as bases públicas e gera os arquivos que o app consulta:

  <saida>/pgfn/meta.json       dados da base (trimestre, data, totais)
  <saida>/pgfn/0000.json ...   dívida ativa da União e do FGTS por CNPJ (10.000 arquivos)
  <saida>/contumazes.json      lista de devedores contumazes da Receita Federal

Uso:
  python robo/atualizar_dados.py --saida site/dados                 baixa tudo sozinho
  python robo/atualizar_dados.py --saida dados --zip a.zip b.zip     usa ZIPs já baixados
  python robo/atualizar_dados.py --saida dados --trimestre 2026_trimestre_03
  python robo/atualizar_dados.py --saida dados --sem-pgfn            só a lista de contumazes

Só usa a biblioteca padrão do Python (3.9+). Fontes:
  PGFN  https://dadosabertos.pgfn.gov.br/  (dados abertos, atualização trimestral)
  RFB   lista pública de devedores contumazes (LC 225/2026)
"""
import argparse
import csv
import datetime as dt
import html
import io
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unicodedata
import urllib.error
import urllib.request
import zipfile

PGFN_RAIZ = "https://dadosabertos.pgfn.gov.br/"
CONTUMAZES_URL = ("https://www.gov.br/receitafederal/pt-br/acesso-a-informacao/acoes-e-programas/"
                  "programas-e-atividades/devedor-contumaz/lista-de-devedores-contumazes")
DIGITOS_SHARD = 4
UA = "Mozilla/5.0 (compatible; ConfereFornecedor/0.1; robo de dados abertos)"
NOMES_PADRAO = ["Dados_abertos_Nao_Previdenciario.zip", "Dados_abertos_Previdenciario.zip",
                "Dados_abertos_FGTS.zip", "Dados_abertos_Sistema_SIDA.zip"]

# Categorias de situação da inscrição (coluna TIPO_SITUACAO_INSCRICAO)
COBRANCA, NEGOCIADA, JUDICIAL, GARANTIA, OUTRA = range(5)
BIT_REGULAR = {NEGOCIADA: 1, JUDICIAL: 2, GARANTIA: 4, OUTRA: 8}
ORIGEM_BIT = {"sida": 1, "prev": 2, "fgts": 4}
TIPO_BIT = {"PRINCIPAL": 1, "CORRESP": 2, "SOLID": 4}

# Posições do registro agregado por CNPJ
(V_COB, N_COB, V_REG, N_REG, M_REG, N_AJU, D_ANT, M_ORI, M_TIPO, I_REC, V_MAX) = range(11)
CAMPOS_SAIDA = ["valor_em_cobranca", "inscricoes_em_cobranca", "valor_regularizado",
                "inscricoes_regularizadas", "tipos_regularizacao (1=negociada/benefício, 2=suspensa por decisão "
                "judicial, 4=garantia, 8=outra)", "inscricoes_ajuizadas", "inscricao_mais_antiga (AAAAMM)",
                "origens (1=dívida geral, 2=previdenciária, 4=FGTS)",
                "tipo_devedor (1=principal, 2=corresponsável, 4=solidário)", "receita_principal (índice em receitas)"]

_TIRA_PONTUACAO = str.maketrans("", "", "./- \t\"'")


def log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def sem_acento(texto):
    texto = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in texto if not unicodedata.combining(c))


def norm_coluna(nome):
    nome = sem_acento(nome.replace("﻿", "")).upper().strip()
    return re.sub(r"[^A-Z0-9]+", "_", nome).strip("_")


def cnpj_valido(d):
    if len(d) != 14 or not d.isdigit() or d == d[0] * 14:
        return False

    def dv(base, pesos):
        resto = sum(int(a) * b for a, b in zip(base, pesos)) % 11
        return "0" if resto < 2 else str(11 - resto)

    p1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    d1 = dv(d[:12], p1)
    d2 = dv(d[:12] + d1, [6] + p1)
    return d[12:] == d1 + d2


# ---------------------------------------------------------------- rede

def abrir(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    return urllib.request.urlopen(req, timeout=timeout)


def baixar_texto(url, tentativas=3):
    for n in range(1, tentativas + 1):
        try:
            with abrir(url) as r:
                bruto = r.read()
            for enc in ("utf-8", "latin-1"):
                try:
                    return bruto.decode(enc)
                except UnicodeDecodeError:
                    continue
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            log(f"  falha ao abrir {url} ({e}); tentativa {n}/{tentativas}")
            time.sleep(5 * n)
    raise RuntimeError(f"não consegui abrir {url}")


def baixar_arquivo(url, destino, tentativas=3):
    for n in range(1, tentativas + 1):
        try:
            with abrir(url, timeout=120) as r, open(destino, "wb") as f:
                total, marca = 0, 0
                while True:
                    bloco = r.read(1 << 20)
                    if not bloco:
                        break
                    f.write(bloco)
                    total += len(bloco)
                    if total - marca >= 200 << 20:
                        marca = total
                        log(f"  {os.path.basename(destino)}: {total >> 20} MB")
            log(f"  baixado {os.path.basename(destino)} ({total >> 20} MB)")
            return destino
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            log(f"  falha no download de {url} ({e}); tentativa {n}/{tentativas}")
            time.sleep(15 * n)
    raise RuntimeError(f"não consegui baixar {url}")


def descobrir_arquivos(trimestre=None):
    """Acha a pasta trimestral mais recente da PGFN e os ZIPs dentro dela."""
    if not trimestre:
        indice = baixar_texto(PGFN_RAIZ)
        pastas = sorted(set(re.findall(r"(\d{4}_trimestre_\d{2})", indice)))
        if not pastas:
            raise RuntimeError("não achei pastas AAAA_trimestre_TT no índice da PGFN; use --trimestre")
        trimestre = pastas[-1]
    pasta = PGFN_RAIZ + trimestre + "/"
    urls = []
    try:
        lista = baixar_texto(pasta)
        for href in re.findall(r'href=["\']([^"\']+\.zip)["\']', lista, flags=re.I):
            if "dados_abertos" in href.lower():
                urls.append(urllib.request.urljoin(pasta, href))
    except RuntimeError:
        pass
    if not urls:  # índice da pasta indisponível: tenta os nomes conhecidos
        urls = [pasta + n for n in NOMES_PADRAO]
    return trimestre, sorted(set(urls))


def tipo_arquivo(nome):
    n = sem_acento(os.path.basename(nome)).lower()
    if "fgts" in n:
        return "fgts"
    if "previdenciario" in n and "nao_previdenciario" not in n and "nao previdenciario" not in n:
        return "prev"
    return "sida"


# ---------------------------------------------------------------- leitura

def ler_valor(texto):
    s = (texto or "").strip().replace("R$", "").replace(" ", "")
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return 0.0


def ler_mes(texto):
    s = (texto or "").strip()
    try:
        if len(s) >= 10 and s[2] == "/" and s[5] == "/":
            return int(s[6:10]) * 100 + int(s[3:5])
        if len(s) >= 7 and s[4] == "-":
            return int(s[0:4]) * 100 + int(s[5:7])
    except ValueError:
        pass
    return 0


_cache_situacao = {}


def classificar(tipo_situacao, situacao):
    chave = (tipo_situacao, situacao)
    if chave in _cache_situacao:
        return _cache_situacao[chave]
    t = sem_acento(tipo_situacao).upper()
    s = sem_acento(situacao).upper()
    if "COBRANCA" in t:
        cat = COBRANCA
    elif any(k in t for k in ("NEGOCIA", "BENEFICIO", "PARCELA", "TRANSAC", "MORATORIA")):
        cat = NEGOCIADA
    elif "JUDICIAL" in t or "SUSPENS" in t:
        cat = JUDICIAL
    elif "GARANTI" in t:
        cat = GARANTIA
    elif not t.strip():  # sem a coluna de tipo: tenta pela situação
        if any(k in s for k in ("PARCEL", "NEGOCIA", "TRANSAC", "BENEFICIO", "MORATORIA")):
            cat = NEGOCIADA
        elif "SUSPENS" in s:
            cat = JUDICIAL
        elif any(k in s for k in ("GARANT", "PENHORA", "DEPOSITO", "SEGURO", "FIANCA")):
            cat = GARANTIA
        elif s.strip():
            cat = COBRANCA
        else:
            cat = OUTRA
    else:
        cat = OUTRA
    _cache_situacao[chave] = cat
    return cat


def achar_coluna(indice, *nomes, contem=None):
    for n in nomes:
        if n in indice:
            return indice[n]
    if contem:
        for nome, i in indice.items():
            if contem in nome:
                return i
    return None


def detectar_codificacao(zf, info):
    with zf.open(info) as f:
        amostra = f.read(256 * 1024)
    try:
        amostra.decode("utf-8")
        return "utf-8-sig"
    except UnicodeDecodeError as e:
        # amostra cortada no meio de um caractere não conta como erro
        if e.start >= len(amostra) - 4:
            return "utf-8-sig"
        return "latin-1"


def processar_zip(caminho, agg, receitas, contagem, limite=0):
    origem = tipo_arquivo(caminho)
    bit_origem = ORIGEM_BIT[origem]
    linhas_total = 0
    with zipfile.ZipFile(caminho) as zf:
        for info in zf.infolist():
            if info.is_dir() or not info.filename.lower().endswith((".csv", ".txt")):
                continue
            enc = detectar_codificacao(zf, info)
            with zf.open(info) as bruto:
                texto = io.TextIOWrapper(bruto, encoding=enc, errors="replace", newline="")
                primeira = texto.readline()
                delim = ";" if primeira.count(";") >= primeira.count(",") else ","
                cabecalho = [norm_coluna(c) for c in next(csv.reader([primeira], delimiter=delim))]
                idx = {nome: i for i, nome in enumerate(cabecalho)}
                c_doc = achar_coluna(idx, "CPF_CNPJ", "CNPJ_CPF", "CNPJ", contem="CNPJ")
                if c_doc is None:
                    log(f"  {info.filename}: sem coluna de CNPJ, ignorado ({cabecalho[:6]})")
                    continue
                c_val = achar_coluna(idx, "VALOR_CONSOLIDADO", contem="VALOR")
                c_tsit = achar_coluna(idx, "TIPO_SITUACAO_INSCRICAO")
                c_sit = achar_coluna(idx, "SITUACAO_INSCRICAO")
                c_dev = achar_coluna(idx, "TIPO_DEVEDOR")
                c_rec = achar_coluna(idx, "RECEITA_PRINCIPAL", contem="RECEITA")
                c_dat = achar_coluna(idx, "DATA_INSCRICAO", contem="DATA")
                c_aju = achar_coluna(idx, "INDICADOR_AJUIZADO", contem="AJUIZ")
                n_col = len(cabecalho)
                log(f"  lendo {os.path.basename(caminho)} › {info.filename} ({enc}, '{delim}', {n_col} colunas)")
                for linha in csv.reader(texto, delimiter=delim):
                    linhas_total += 1
                    if limite and linhas_total > limite:
                        break
                    if len(linha) < n_col:
                        continue
                    doc = linha[c_doc].translate(_TIRA_PONTUACAO)
                    if len(doc) != 14 or not doc.isdigit():
                        continue  # CPF (mascarado na base) ou linha inválida
                    valor = ler_valor(linha[c_val]) if c_val is not None else 0.0
                    tsit = linha[c_tsit] if c_tsit is not None else ""
                    sit = linha[c_sit] if c_sit is not None else ""
                    cat = classificar(tsit, sit)
                    contagem[tsit.strip() or "(vazio)"] = contagem.get(tsit.strip() or "(vazio)", 0) + 1
                    r = agg.get(doc)
                    if r is None:
                        r = agg[doc] = [0.0, 0, 0.0, 0, 0, 0, 0, 0, 0, -1, -1.0]
                    if cat == COBRANCA:
                        r[V_COB] += valor
                        r[N_COB] += 1
                    else:
                        r[V_REG] += valor
                        r[N_REG] += 1
                        r[M_REG] |= BIT_REGULAR[cat]
                    if c_aju is not None and linha[c_aju].strip()[:1].upper() == "S":
                        r[N_AJU] += 1
                    if c_dat is not None:
                        mes = ler_mes(linha[c_dat])
                        if mes and (r[D_ANT] == 0 or mes < r[D_ANT]):
                            r[D_ANT] = mes
                    r[M_ORI] |= bit_origem
                    if c_dev is not None:
                        dev = sem_acento(linha[c_dev]).upper()
                        for chave, bit in TIPO_BIT.items():
                            if chave in dev:
                                r[M_TIPO] |= bit
                                break
                    if c_rec is not None and valor > r[V_MAX]:
                        rec = linha[c_rec].strip()[:60]
                        if rec not in receitas:
                            receitas[rec] = len(receitas)
                        r[I_REC] = receitas[rec]
                        r[V_MAX] = valor
                    if linhas_total % 2_000_000 == 0:
                        log(f"    {linhas_total:,} linhas, {len(agg):,} CNPJs".replace(",", "."))
            if limite and linhas_total > limite:
                break
    return linhas_total


def gravar_indice(agg, receitas, saida, meta):
    pasta = os.path.join(saida, "pgfn")
    tmp = pasta + ".novo"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    grupos = {}
    for doc, r in agg.items():
        grupos.setdefault(doc[:DIGITOS_SHARD], []).append(doc)
    for n in range(10 ** DIGITOS_SHARD):
        prefixo = str(n).zfill(DIGITOS_SHARD)
        dados = {}
        for doc in sorted(grupos.get(prefixo, [])):
            r = agg[doc]
            dados[doc] = [int(r[V_COB] + 0.5), r[N_COB], int(r[V_REG] + 0.5), r[N_REG], r[M_REG],
                          r[N_AJU], r[D_ANT], r[M_ORI], r[M_TIPO], r[I_REC]]
        with open(os.path.join(tmp, prefixo + ".json"), "w", encoding="utf-8") as f:
            json.dump(dados, f, ensure_ascii=False, separators=(",", ":"))
    meta["receitas"] = [nome for nome, _ in sorted(receitas.items(), key=lambda x: x[1])]
    with open(os.path.join(tmp, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    shutil.rmtree(pasta, ignore_errors=True)
    os.replace(tmp, pasta)


def atualizar_pgfn(saida, zips, trimestre, limite, minimo_cnpjs=100_000):
    temporaria = None
    baixou_sozinho = not zips
    try:
        if not zips:
            trimestre, urls = descobrir_arquivos(trimestre)
            log(f"PGFN: trimestre {trimestre}, {len(urls)} arquivo(s)")
            temporaria = tempfile.mkdtemp(prefix="pgfn_")
            zips = []
            for url in urls:
                destino = os.path.join(temporaria, os.path.basename(url))
                try:
                    zips.append(baixar_arquivo(url, destino))
                except RuntimeError as e:
                    log(f"  aviso: {e}")
            if not zips:
                raise RuntimeError("nenhum arquivo da PGFN foi baixado")
        # um arquivo por tipo (geral, previdenciário, FGTS): evita contar a mesma dívida duas vezes
        por_tipo = {}
        for z in zips:
            t = tipo_arquivo(z)
            if t in por_tipo:
                maior = max(por_tipo[t], z, key=os.path.getsize)
                log(f"  aviso: dois arquivos do tipo '{t}'; usando o maior ({os.path.basename(maior)})")
                por_tipo[t] = maior
            else:
                por_tipo[t] = z
        if "sida" not in por_tipo:
            raise RuntimeError("faltou o arquivo principal da dívida ativa (Não Previdenciário/SIDA)")
        agg, receitas, contagem, linhas = {}, {}, {}, 0
        for t in ("sida", "prev", "fgts"):
            if t in por_tipo:
                linhas += processar_zip(por_tipo[t], agg, receitas, contagem, limite)
        if not agg:
            raise RuntimeError("nenhum CNPJ encontrado nos arquivos da PGFN")
        if baixou_sozinho and not limite and len(agg) < minimo_cnpjs:
            # proteção: não publica uma base pela metade se o download veio incompleto
            raise RuntimeError(f"só {len(agg)} CNPJs na base; esperava mais de {minimo_cnpjs}. Nada foi publicado")
        inscricoes = sum(r[N_COB] + r[N_REG] for r in agg.values())
        meta = {
            "versao": 1,
            "fonte": "PGFN – Dados abertos da Dívida Ativa da União e do FGTS",
            "url_fonte": PGFN_RAIZ,
            "trimestre": trimestre or "informado manualmente",
            "arquivos": [os.path.basename(z) for z in por_tipo.values()],
            "gerado_em": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "linhas_lidas": linhas,
            "cnpjs": len(agg),
            "inscricoes": inscricoes,
            "digitos_shard": DIGITOS_SHARD,
            "campos": CAMPOS_SAIDA,
            "tipos_situacao_encontrados": dict(sorted(contagem.items(), key=lambda x: -x[1])),
        }
        gravar_indice(agg, receitas, saida, meta)
        log(f"PGFN: {len(agg):,} CNPJs e {inscricoes:,} inscrições gravados em {saida}/pgfn".replace(",", "."))
    finally:
        if temporaria:
            shutil.rmtree(temporaria, ignore_errors=True)


# ---------------------------------------------------------------- devedores contumazes

def extrair_contumazes(pagina):
    pagina = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", pagina)
    texto = html.unescape(re.sub(r"<[^>]+>", " | ", pagina))
    texto = re.sub(r"\s+", " ", texto)
    achados, vistos = [], set()
    padrao = re.compile(r"(\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2})")
    partes = list(padrao.finditer(texto))
    for i, m in enumerate(partes):
        doc = re.sub(r"\D", "", m.group(1))
        if doc in vistos or not cnpj_valido(doc):
            continue
        fim = partes[i + 1].start() if i + 1 < len(partes) else min(len(texto), m.end() + 400)
        trecho = texto[m.end():fim]
        data = re.search(r"(\d{2}/\d{2}/\d{4})", trecho)
        nome = trecho[:data.start()] if data else trecho[:160]
        nome = re.sub(r"[|·•]+", " ", nome).strip(" -–:;,")
        nome = re.sub(r"\s+", " ", nome)[:160]
        vistos.add(doc)
        achados.append({"cnpj": doc, "nome": nome, "desde": data.group(1) if data else ""})
    return achados


def atualizar_contumazes(saida):
    destino = os.path.join(saida, "contumazes.json")
    try:
        empresas = extrair_contumazes(baixar_texto(CONTUMAZES_URL))
        if not empresas:
            raise RuntimeError("nenhum CNPJ encontrado na página")
    except RuntimeError as e:
        log(f"Contumazes: não atualizei ({e}); mantenho o arquivo anterior, se houver")
        if not os.path.exists(destino):
            with open(destino, "w", encoding="utf-8") as f:
                json.dump({"fonte": CONTUMAZES_URL, "atualizado_em": None, "empresas": [],
                           "erro": str(e)}, f, ensure_ascii=False, indent=1)
        return False
    with open(destino, "w", encoding="utf-8") as f:
        json.dump({"fonte": CONTUMAZES_URL,
                   "atualizado_em": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                   "empresas": empresas}, f, ensure_ascii=False, indent=1)
    log(f"Contumazes: {len(empresas)} empresas gravadas em {destino}")
    return True


def main():
    ap = argparse.ArgumentParser(description="Gera as bases do Confere Fornecedor.")
    ap.add_argument("--saida", default="dados", help="pasta de saída (padrão: dados)")
    ap.add_argument("--zip", nargs="*", default=[], help="ZIPs da PGFN já baixados")
    ap.add_argument("--trimestre", help="pasta da PGFN, ex.: 2026_trimestre_03")
    ap.add_argument("--sem-pgfn", action="store_true", help="não atualiza a dívida ativa")
    ap.add_argument("--sem-contumazes", action="store_true", help="não atualiza a lista de contumazes")
    ap.add_argument("--limite-linhas", type=int, default=0, help="para testes: lê só N linhas")
    a = ap.parse_args()
    os.makedirs(a.saida, exist_ok=True)
    if not a.sem_contumazes:
        atualizar_contumazes(a.saida)
    if not a.sem_pgfn:
        try:
            atualizar_pgfn(a.saida, a.zip, a.trimestre, a.limite_linhas)
        except RuntimeError as e:
            log(f"ERRO na base da PGFN: {e}")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
