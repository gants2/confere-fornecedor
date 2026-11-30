# Confere Fornecedor (v0.1)

**App no ar:** https://gants2.github.io/confere-fornecedor/

App que confere se os seus fornecedores estão em dia com o governo: cadastro na Receita, dívida ativa da União e do FGTS (PGFN), lista de devedores contumazes e validade das certidões.

## Usar agora

1. Abra o `index.html` no navegador (Chrome, Edge ou Safari).
2. Cole os CNPJs ou importe uma planilha CSV e clique em **Conferir**.

Aberto direto do computador, o app já consulta o cadastro na Receita e controla as certidões. A dívida ativa e a lista de devedores contumazes entram quando o app é publicado junto com o robô (abaixo).

## Publicar com tudo automático (grátis, no GitHub)

1. Crie uma conta em github.com e um repositório **público** (o GitHub Pages grátis exige isso; o código e as bases são públicos, e a sua lista de fornecedores nunca sai do seu navegador).
2. Envie todos os arquivos desta pasta, inclusive `.github/workflows/atualizar-dados.yml`. Se a pasta `.github` não subir, crie o arquivo pelo site (Add file › Create new file) com esse mesmo caminho e cole o conteúdo.
3. Em Settings › Pages, escolha **Source: GitHub Actions**.
4. Em Actions › "Atualizar dados e publicar", clique em **Run workflow**. A primeira vez leva uns 20 a 40 minutos.
5. O link do app aparece em Settings › Pages (algo como `https://seu-usuario.github.io/nome-do-repo/`).

Depois disso o robô roda sozinho todo dia 6 do mês: baixa a base nova da PGFN quando sair, atualiza a lista de contumazes e republica o app. Se o download vier incompleto, ele não publica nada e o app continua com a base anterior.

### Se o robô não conseguir baixar da PGFN

Baixe os ZIPs do trimestre em dadosabertos.pgfn.gov.br e rode no seu computador (Python 3.9 ou mais novo, sem instalar nada):

    python robo/atualizar_dados.py --saida dados --zip Dados_abertos_*.zip

Depois publique o `index.html` junto com a pasta `dados/` gerada.

## O que cada carimbo quer dizer

- **Risco**: CNPJ inapto, suspenso ou baixado; dívida ativa em cobrança; devedor contumaz; ou certidão positiva.
- **Atenção**: dívida negociada, suspensa ou garantida; certidão vencida ou vencendo em até 15 dias.
- **Incompleto**: faltou conferir algo (o cadastro não respondeu ou a dívida federal não foi conferida).
- **Nada consta**: nada encontrado nas bases conferidas. Não substitui a certidão oficial.

## Fontes e limites

- Cadastro: dados abertos do CNPJ via BrasilAPI. É grátis e pede uso moderado, de pessoa real; não serve para varrer milhares de CNPJs.
- Dívida ativa: dados abertos da PGFN, atualizados a cada trimestre. Não incluem débitos que ainda estão na Receita sem inscrição, nem dívidas estaduais e municipais.
- Devedores contumazes: lista pública da Receita Federal (LC 225/2026).
- A lista de fornecedores fica salva só no navegador de quem usa. Use **Salvar backup** de vez em quando.

## Próximos passos

- Certidões automáticas (CND federal, FGTS, trabalhista, estadual) por API paga.
- Login e lista compartilhada entre as pessoas da empresa.
- Alerta por e-mail ou WhatsApp quando um fornecedor mudar de status.
- Ler os XMLs das notas de compra e montar a lista de fornecedores sozinho.
