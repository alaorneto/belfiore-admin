# Roteiro de QA do fluxo completo

Este roteiro valida o fluxo operacional principal do Belfiori Admin: cadastros básicos, compras, estoque, receitas, produtos, produção e vendas.

## Dados fictícios usados nesta rodada

Rodada executada em 2026-05-04 com sufixo `20260504232027`.

- Fornecedor: `Fornecedor QA 20260504232027`
- Ingrediente: `Farinha QA 20260504232027`
- Consumível: `Embalagem QA 20260504232027`
- Compra: `Compra 12`
- Receita: `Massa QA 20260504232027`
- Produção de receita: `Produção 3`
- Produto: `Ravioli QA 20260504232027`
- Produção de produto: `Produção 1`
- Cliente: `Cliente QA 20260504232027`
- Venda: `Venda 1`

## Roteiro para teste manual

### 1. Cadastrar fornecedor

1. Acesse `Compras > Fornecedores`.
2. Clique em adicionar.
3. Preencha identificador, nome, telefone e pessoa de contato.
4. Salve.
5. Confira na listagem se a primeira coluna é o identificador e a segunda é o nome.

Resultado esperado: o fornecedor aparece na lista com busca, zebra, bordas e ordenação no padrão do Unfold.

### 2. Cadastrar ingrediente e apresentação

1. Acesse `Cadastros básicos > Ingredientes`.
2. Cadastre um ingrediente com categoria.
3. Em apresentações, cadastre `Pacote 1 kg`, quantidade `1`, unidade `Quilos`.
4. Salve.
5. Reabra o ingrediente e confirme que a unidade de estoque foi inferida como gramas.

Resultado esperado: não deve ser possível misturar unidades incompatíveis nas apresentações, como quilos e litros no mesmo ingrediente.

### 3. Cadastrar consumível e apresentação

1. Acesse `Cadastros básicos > Consumíveis`.
2. Cadastre um consumível com categoria.
3. Em apresentações, cadastre `Unidade`, quantidade `1`, unidade `Unidade`.
4. Salve.

Resultado esperado: a apresentação fica disponível para uso em compras.

### 4. Registrar compra

1. Acesse `Compras > Compras`.
2. Selecione fornecedor e data.
3. Em itens da compra, crie uma linha do tipo `Ingrediente`.
4. Selecione a apresentação do ingrediente, informe quantidade, validade, lote e preço unitário.
5. Crie uma segunda linha do tipo `Consumível`.
6. Selecione a apresentação do consumível, informe quantidade, lote e preço unitário.
7. Salve.

Resultado esperado: a entrada no estoque é calculada automaticamente sempre que item ou quantidade mudar. A compra passa a mostrar o total e cria lotes de estoque.

### 5. Cadastrar receita

1. Acesse `Receitas > Receitas`.
2. Cadastre nome, rendimento e unidade.
3. Em ingredientes da receita, selecione o ingrediente e informe a quantidade.
4. Opcionalmente, em trabalhos da receita, selecione um profissional e informe horas.
5. Salve.

Resultado esperado: unidade e custo aparecem automaticamente conforme o ingrediente, receita componente ou profissional selecionado. Custos devem aparecer em moeda `R$` com duas casas.

### 6. Produzir receita

1. Acesse `Estoque > Produção de receitas`.
2. Selecione a receita.
3. Informe a quantidade de execuções da receita.
4. Informe datas de produção e validade.
5. Salve.

Resultado esperado: o sistema debita ingredientes/receitas componentes e cria lote da receita produzida. Não deve permitir produzir sem estoque suficiente.

### 7. Cadastrar produto

1. Acesse `Receitas > Produtos`.
2. Cadastre nome, descrição e margem.
3. Adicione a receita produzida como componente do produto.
4. Adicione consumíveis, ingredientes extras e trabalho quando aplicável.
5. Salve.

Resultado esperado: custos e preço sugerido aparecem no resumo do produto.

### 8. Produzir produto

1. Acesse `Estoque > Produção de produtos`.
2. Selecione o produto.
3. Informe quantidade, data de produção e validade.
4. Salve.

Resultado esperado: o sistema debita receitas, ingredientes e consumíveis necessários e cria lote do produto.

### 9. Cadastrar cliente

1. Acesse `Vendas > Clientes`.
2. Cadastre nome, email e telefone.
3. Salve.

Resultado esperado: o cliente aparece na listagem padrão do Unfold.

### 10. Registrar venda

1. Acesse `Vendas > Vendas`.
2. Selecione cliente, data, forma de pagamento e produto.
3. Salve como `Pedido recebido`.
4. Altere o status para `Pronta para entrega`.
5. Salve.

Resultado esperado: o sistema reserva/debita o estoque do produto, respeitando validade dos lotes. Venda com estoque reservado fica bloqueada para alteração indevida.

### 11. Conferir painel de estoque

1. Acesse `Estoque > Painel de estoque`.
2. Confira as tabelas de produtos, receitas, ingredientes e consumíveis.
3. Pesquise os itens cadastrados.
4. Clique no detalhe de cada item.

Resultado esperado: o painel mostra saldo atual por tipo, e o detalhe mostra extrato de movimentações com saldo acumulado do mais recente para o mais antigo.

### 12. Conferir bloqueios históricos

1. Tente abrir uma receita já produzida.
2. Confirme que aparece aviso de bloqueio e link para criar nova receita a partir dela.
3. Tente abrir um produto já produzido ou vendido.
4. Confirme que aparece aviso de bloqueio e link para criar novo produto a partir dele.
5. Tente excluir uma receita com lote histórico.

Resultado esperado: o sistema não permite alterar ou excluir registros com vínculos históricos, e explica o motivo em português.

## Achados desta rodada

### Corrigidos

- Tela de compra e venda quebravam com `TypeError` ao exibir aviso HTML de bloqueio histórico. Corrigido.
- Produções processadas e vendas com reserva ainda tinham caminhos de exclusão por cascata. Corrigido com `PROTECT` em `LoteReceita.producao`, `LoteProduto.producao` e `ReservaVendaProduto.venda_item`.
- Receita e produto usados historicamente agora têm bloqueio no modelo, não apenas no admin.
- Templates redundantes e assets duplicados foram removidos.

### Pontos a melhorar

- O texto de `CompraItem.__str__` ainda pode confundir: uma compra de 5 pacotes de 1 kg aparece como `5 g`, porque usa a quantidade comprada com a unidade base do item. O ideal é exibir apresentação comprada e entrada no estoque separadamente.
- A lógica de bloqueio histórico ainda está parcialmente duplicada entre modelos e admin. O ideal é consolidar mensagens e contadores em um serviço de domínio reutilizável.
- `receita-admin-live.js` usa monitoramento periódico para detectar alterações em campos dinâmicos. Funciona, mas o ideal é substituir por eventos mais precisos do formset/Select2 quando possível.
- O painel de estoque é uma tela customizada. Ele usa classes do Unfold, mas não é um changelist nativo; futuramente pode valer criar uma camada baseada em `ModelAdmin`/views de consulta para ganhar paginação, ações e ordenação padrão.
- Faltam testes end-to-end automatizados com navegador. A recomendação é criar uma suíte Playwright para fluxo completo de compras, receitas, produção e venda.

## Validações automatizadas

Execute:

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py test gestao
```

Resultado esperado nesta rodada:

- `System check identified no issues`
- `44 tests OK`
