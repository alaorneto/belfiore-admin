# Plano de testes do sistema Belfiori

Este roteiro cobre testes automatizados e testes manuais de interface para validar o fluxo completo do sistema.

## 1. Sanidade de URLs e endpoints

- Acessar `/admin/` e validar o dashboard inicial.
- Acessar todas as changelists registradas no admin.
- Acessar todas as telas de criação registradas no admin.
- Acessar endpoints customizados:
  - `/admin/gestao/estoque/`
  - `/admin/gestao/estoque/<tipo>/<id>/`
  - `/admin/gestao/unidade/<tipo>/<id>/`
- Validar que tipos inválidos de estoque retornam `404`.
- Validar que páginas protegidas exigem usuário autenticado.

## 2. Idioma e padronização visual

- Confirmar que a busca das listagens exibe `Digite para pesquisar`.
- Confirmar que a busca lateral exibe `Pesquisar módulos e cadastros...`.
- Confirmar que botões e mensagens customizadas aparecem em português.
- Comparar tabelas customizadas com changelists do Unfold:
  - borda externa;
  - bordas entre linhas;
  - zebra;
  - espaçamento de células;
  - ícones de ordenação;
  - busca acima da tabela.

## 3. Cadastros básicos

- Cadastrar fornecedor.
- Cadastrar cliente.
- Cadastrar categoria de ingrediente e categoria de consumível.
- Cadastrar ingrediente com apresentações compatíveis.
- Bloquear apresentação incompatível com a unidade base do ingrediente.
- Cadastrar consumível com apresentações compatíveis.
- Bloquear apresentação incompatível com a unidade base do consumível.
- Validar que apresentações usadas em compras não podem ser excluídas.

## 4. Compras

- Criar compra com fornecedor e data.
- Inserir item do tipo ingrediente.
- Inserir item do tipo consumível na mesma compra.
- Remover linha, adicionar novamente e trocar tipo do item.
- Validar que o subselect troca corretamente entre ingredientes e consumíveis.
- Validar cálculo de entrada no estoque ao alterar quantidade.
- Validar recálculo de entrada no estoque ao alterar apresentação.
- Validar preço unitário em formato brasileiro.
- Validar bloqueio de alteração de compra quando lote já foi consumido.

## 5. Receitas

- Cadastrar receita com rendimento e modo de preparo.
- Inserir ingredientes e validar unidade automática.
- Inserir receita componente e validar unidade automática.
- Inserir trabalho e validar custo.
- Alterar ingrediente, receita componente, quantidade e horas, conferindo recálculo inline.
- Produzir receita com estoque suficiente.
- Bloquear produção de receita com estoque insuficiente.
- Bloquear edição de receita já usada historicamente.
- Criar cópia de receita bloqueada e editar a nova versão.

## 6. Produtos

- Cadastrar produto com nome, descrição e modo de preparo.
- Inserir receitas, ingredientes, consumíveis e trabalho nessa ordem.
- Validar unidade automática em receitas, ingredientes e consumíveis.
- Alterar item e quantidade em cada seção, conferindo recálculo inline.
- Inserir adicional percentual e validar:
  - custo de produção do produto;
  - total de adicionais;
  - total após adicionais;
  - margem de lucro;
  - preço sugerido;
  - preço manual.
- Confirmar que lotes de produto não aparecem no cadastro do produto.
- Produzir produto com estoque suficiente.
- Bloquear produção de produto com estoque insuficiente.
- Bloquear edição de produto já produzido ou vendido.
- Criar cópia de produto bloqueado e editar a nova versão.

## 7. Estoque

- Validar painel consolidado com quatro tabelas:
  - produtos;
  - receitas;
  - ingredientes;
  - consumíveis.
- Validar que quantidade exibida é saldo disponível.
- Validar busca em cada tabela.
- Validar ordenação por item, quantidade e unidade.
- Entrar no detalhe de cada tipo de item.
- Validar extrato com entradas, saídas e saldo corrente.
- Validar perdas de estoque e atualização do saldo.

## 8. Vendas

- Criar venda com cliente, data, entrega e forma de pagamento.
- Inserir produto e quantidade.
- Validar preço unitário automático.
- Validar total da venda.
- Bloquear reserva/entrega com estoque insuficiente.
- Confirmar reserva de estoque quando venda fica pronta para entrega.
- Confirmar manutenção do histórico quando venda é entregue.
- Bloquear exclusão de venda com reserva histórica.

## 9. Dashboard

- Validar compras do mês atual e mês anterior.
- Validar receita de vendas do mês atual e mês anterior.
- Validar lucro bruto e margem de lucro.
- Validar gráfico de compras e receitas dos últimos seis meses.
- Validar produtos mais vendidos.
- Validar menores saldos de estoque.
- Confirmar que o dashboard é a landing page em `/admin/`.
