# Confere Fornecedor (v0.4)

**App no ar:** https://gants2.github.io/confere-fornecedor/

App que confere se os seus fornecedores estão em dia com o governo: cadastro na Receita, dívida ativa da União e do FGTS (PGFN), lista de devedores contumazes e validade das certidões. Com os XMLs das notas de compra, mostra também quem já destaca a CBS e o IBS que começam em 2027.

## Usar

1. Abra o app no navegador (Chrome, Edge ou Safari). No celular, dá para "Adicionar à tela inicial" e usar como app.
2. Em **Pesquisar por**, escolha **CNPJ** ou **Chave da nota** e digite só os números: os pontos, a barra, o traço (e os espaços da chave) entram sozinhos, e o app avisa na hora se o número confere. **Enter** já confere e deixa o campo pronto para o próximo. Para colar vários de uma vez (ou com o nome junto), use **Lista**. Também dá para importar:
   - planilha de fornecedores em CSV ou Excel (.xlsx), por exemplo a exportada do sistema da loja; o nome fantasia vira o apelido do fornecedor;
   - XMLs das notas de compra (NF-e), soltos ou num ZIP: o app soma quanto você compra de cada fornecedor, mostra quanto das compras vem de fornecedor em risco, do Simples e do MEI, e confere se cada fornecedor já destaca a CBS e o IBS na nota.

Tudo é lido no próprio navegador; nada é enviado para fora.

## O que o app faz sozinho

- Reconsulta o cadastro de cada fornecedor a cada 30 dias (dá para mudar em Ajustes) e consulta na hora quem ficou sem consulta.
- Avisa quando um fornecedor muda de situação (CNPJ inapto, entrou na dívida ativa, entrou na lista de contumazes) e guarda o histórico.
- Quando sai uma base nova da PGFN, atualiza a dívida ativa de todo mundo.
- Aceita o CNPJ alfanumérico (com letras), emitido pela Receita desde 31/07/2026.

## CBS e IBS nas notas (v0.3)

Em 2027 a CBS substitui o PIS e a Cofins (alíquota padrão de 10,4%, mais 0,1% de IBS). Enquanto o split payment não funciona, o crédito de quem compra sai da CBS e do IBS destacados corretamente na nota (art. 48 da LC 214/2025). Por isso o app lê, em cada XML de compra, o grupo IBSCBS (NT 2025.002) e o regime do emitente (CRT):

- **Destaca**: a nota mais recente do fornecedor traz CBS e IBS.
- **Sem CBS na nota** (etiqueta): fornecedor do regime normal que ainda não destaca, obrigatório desde 03/08/2026; ou qualquer nota de 2027 sem destaque (essas também deixam o carimbo em **Atenção**).
- **Ainda não destaca**: fornecedor do Simples em 2026 (para o Simples, o destaque é obrigatório a partir de 1º/01/2027).
- **MEI**: não destaca e não gera crédito de CBS e IBS.

O resumo da lista mostra quanto das compras vem de fornecedores do Simples ou MEI (que em geral dão menos crédito; empresas do Simples podem optar pelo Simples híbrido de 1º a 31/03/2027, valendo a partir de julho) e quantos fornecedores já destacam ou ainda não destacam a CBS e o IBS. O app confere se o imposto foi destacado, não se o valor está certo, e precisa do XML completo (o resumo baixado da SEFAZ não traz os impostos).

## Publicação e robô (GitHub)

O workflow `.github/workflows/atualizar-dados.yml` roda toda segunda-feira (e quando você clica em **Run workflow** na aba Actions):

1. vê qual é o trimestre mais novo da PGFN e só baixa a base de novo quando sai um trimestre novo (a base processada fica guardada no cache do GitHub);
2. atualiza a lista de devedores contumazes da Receita;
3. publica o app no GitHub Pages;
4. salva `dados/contumazes.json` e `dados/status.json` no repositório. Isso serve de reserva se o site da Receita estiver fora do ar e mantém o agendamento ativo (o GitHub desliga agendamentos de repositório público parado há 60 dias).

Se a PGFN estiver fora do ar, o robô publica a última base boa. O app mostra no topo se o robô ficou parado ou se a base ficou velha.

Para publicar do zero: repositório **público**, Settings › Pages › **Source: GitHub Actions**, e Actions › "Atualizar dados e publicar" › **Run workflow** (a primeira vez leva uns 20 a 40 minutos).

### Se o robô não conseguir baixar da PGFN

Baixe os ZIPs do trimestre em dadosabertos.pgfn.gov.br e rode no seu computador (Python 3.9 ou mais novo, sem instalar nada):

    python robo/atualizar_dados.py --saida dados --zip Dados_abertos_*.zip

### Se a lista de devedores contumazes não carregar

Em **Ajustes**, cole o conteúdo da página da lista na Receita (Ctrl+A, Ctrl+C). O app usa a lista mais recente entre a do robô e a colada.

## O que cada carimbo quer dizer

- **Risco**: CNPJ inapto, suspenso ou baixado; dívida ativa em cobrança; devedor contumaz; ou certidão positiva.
- **Atenção**: dívida negociada, suspensa ou garantida; certidão vencida ou vencendo em até 15 dias; nota de 2027 sem CBS e IBS destacados.
- **Incompleto**: faltou conferir algo (o cadastro não respondeu ou a dívida federal não foi conferida).
- **Nada consta**: nada encontrado nas bases conferidas. Não substitui a certidão oficial.

## Fontes e limites

- Cadastro: dados abertos do CNPJ via BrasilAPI (com Minha Receita e CNPJá de reserva). É grátis e pede uso moderado. As consultas gratuitas podem ainda não trazer CNPJ alfanumérico; nesse caso o app indica o comprovante no site da Receita.
- Dívida ativa: dados abertos da PGFN, atualizados a cada trimestre. Não incluem débitos que ainda estão na Receita sem inscrição, nem dívidas estaduais e municipais.
- Devedores contumazes: lista pública da Receita Federal (LC 225/2026).
- A lista de fornecedores fica salva só no navegador de quem usa. Use **Salvar backup** de vez em quando.

## Próximos passos

- Lista compartilhada entre as pessoas da loja (planilha Google por trás, como no app de reposição).
- Alerta por e-mail ou WhatsApp quando um fornecedor mudar de situação.
- Certidões automáticas (CND federal, FGTS, trabalhista, estadual) por API paga.
