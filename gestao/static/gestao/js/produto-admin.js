(function () {
    const utils = window.GestaoAdmin;
    const LINHA_SELECTORS = 'select[name$="-receita"], select[name$="-ingrediente"], select[name$="-consumivel"], select[name$="-profissional"], select[name$="-produto_componente"]';

    // Este script só faz sentido no formulário de cadastro/edição de produto, onde existem
    // os grupos inline (#receitas-group, #ingredientes-group, ...) e o campo de margem.
    // Na *lista* de produtos esses grupos não existem: sem este guarda, recalcularResumo()
    // somaria zero e sobrescreveria os valores já calculados pelo servidor (preço aparecendo
    // como R$ 0,00 na changelist). O campo de margem só existe no formulário, nunca na lista.
    function ehFormularioDeProduto() {
        return document.getElementById("id_margem_lucro_percentual") !== null;
    }

    function closestSection(node) {
        let current = node;
        while (current && current.parentElement) {
            if (current.matches && (current.matches("fieldset") || current.classList.contains("module"))) {
                return current;
            }
            current = current.parentElement;
        }
        return node;
    }

    function moverResumoParaFinal() {
        const marker = document.querySelector('[data-produto-summary="subtotal_pre_adicionais"], .field-subtotal_pre_adicionais_formatado');
        const resumo = marker ? closestSection(marker) : document.querySelector(".produto-resumo-custos");
        if (!resumo || resumo.dataset.produtoResumoMovido) {
            return;
        }

        const grupos = Array.from(document.querySelectorAll('[id$="-group"], .inline-group, .js-inline-admin-formset'));
        const ultimoGrupo = grupos.filter((grupo) => grupo !== resumo).pop();
        if (!ultimoGrupo || !ultimoGrupo.parentElement) {
            return;
        }
        ultimoGrupo.parentElement.insertBefore(resumo, ultimoGrupo.nextSibling);
        resumo.dataset.produtoResumoMovido = "1";
    }

    function setCell(row, className, key, value) {
        const cell = row && row.querySelector(className);
        if (!cell) {
            return;
        }
        utils.displayElement(cell, key, "produto").textContent = value || "-";
    }

    function setCusto(row, value, pendente) {
        const cell = row && row.querySelector(".field-custo_formatado");
        if (!cell) {
            return;
        }
        if (pendente) {
            utils.displayElement(cell, "custo", "produto").innerHTML = utils.pendenteBadge();
            cell.dataset.produtoCusto = "0";
            cell.dataset.produtoPendente = "1";
        } else {
            const displayValue = value || "-";
            utils.displayElement(cell, "custo", "produto").innerHTML = utils.moneyMarkup(displayValue);
            cell.dataset.produtoCusto = displayValue === "-" ? "0" : String(displayValue);
            delete cell.dataset.produtoPendente;
        }
    }

    function tipoDoSelect(select) {
        if (select.name.endsWith("-produto_componente")) {
            return "produto"; // linha de "Produtos do kit"
        }
        if (select.name.endsWith("-receita")) {
            return "receita";
        }
        if (select.name.endsWith("-ingrediente")) {
            return "ingrediente";
        }
        if (select.name.endsWith("-consumivel")) {
            return "consumivel";
        }
        if (select.name.endsWith("-profissional")) {
            return "profissional";
        }
        return null;
    }

    // Ciclo das linhas (fetch de unidade/custo, eventos, monitor) vem do módulo comum
    // linhas-live.js; aqui só dizemos como renderizar cada linha e o que recalcular depois.
    const linhas = utils.linhasLive({
        namespace: "produto",
        selectors: LINHA_SELECTORS,
        tipoDoSelect: tipoDoSelect,
        aplicar: function (row, data) {
            if (data) {
                setCell(row, ".field-unidade_automatica", "unidade", data.unidade);
                setCusto(row, data.custo, data.pendente);
            } else {
                setCell(row, ".field-unidade_automatica", "unidade", "-");
                setCusto(row, "-", false);
            }
        },
        limpar: function (row) {
            setCell(row, ".field-unidade_automatica", "unidade", "-");
            setCusto(row, "-");
        },
        posAtualizar: recalcularResumo,
    });

    function moneyValueFromCell(cell) {
        if (!cell) {
            return 0;
        }
        const value = cell.dataset.produtoCusto || cell.textContent;
        return utils.decimalBR(value.replace(/[^\d,.-]/g, ""));
    }

    function somaLinhas(selector) {
        return Array.from(document.querySelectorAll(selector)).reduce((total, cell) => total + moneyValueFromCell(cell), 0);
    }

    function setResumo(summaryKey, value) {
        const display = document.querySelector(`[data-produto-summary="${summaryKey}"]`);
        if (!display) {
            return;
        }
        display.innerHTML = utils.moneyMarkup(utils.moneyBR(value));
    }

    function temLinhaPendente() {
        return document.querySelector(
            '#receitas-group .field-custo_formatado[data-produto-pendente="1"],' +
            '#ingredientes-group .field-custo_formatado[data-produto-pendente="1"],' +
            '#consumiveis-group .field-custo_formatado[data-produto-pendente="1"],' +
            '#itens_kit-group .field-custo_formatado[data-produto-pendente="1"]'
        ) !== null;
    }

    function setResumoPendente(trabalho) {
        // Só as linhas que dependem do custo dos componentes ficam "Preços incompletos".
        // "Custo trabalho" tem custo/hora próprio (segue calculado) e "Preço de venda"
        // com preço manual definido mostra o manual (vale por si). Espelha o critério
        // do servidor (ProdutoAdmin._resumo_custo).
        const badge = '<span class="belf-badge belf-badge--amber">Preços incompletos</span>';
        ["custo_componentes", "subtotal_pre_adicionais", "total_adicionais",
         "subtotal_pos_adicionais", "preco_sugerido"].forEach((key) => {
            const display = document.querySelector(`[data-produto-summary="${key}"]`);
            if (display) {
                display.innerHTML = badge;
            }
        });

        setResumo("custo_trabalho", trabalho);

        const precoManualInput = document.getElementById("id_preco_venda_manual");
        if (precoManualInput && precoManualInput.value) {
            setResumo("preco_venda", utils.decimalBR(precoManualInput.value));
        } else {
            const display = document.querySelector('[data-produto-summary="preco_venda"]');
            if (display) {
                display.innerHTML = badge;
            }
        }
    }

    function recalcularResumo() {
        const trabalho = somaLinhas("#trabalhos-group .field-custo_formatado");

        if (temLinhaPendente()) {
            setResumoPendente(trabalho);
            return;
        }

        const componentes = somaLinhas(
            "#receitas-group .field-custo_formatado, #ingredientes-group .field-custo_formatado, " +
            "#consumiveis-group .field-custo_formatado, #itens_kit-group .field-custo_formatado"
        );
        const custoProducao = componentes + trabalho;
        let adicionais = 0;

        document.querySelectorAll("#adicionais-group tr").forEach((row) => {
            const percentualInput = row.querySelector('input[name$="-percentual"]');
            const valorCell = row.querySelector(".field-custo_formatado");
            if (!percentualInput || !valorCell) {
                return;
            }
            const valor = custoProducao * utils.decimalBR(percentualInput.value) / 100;
            adicionais += valor;
            setCusto(row, utils.moneyBR(valor), false);
        });

        const totalAposAdicionais = custoProducao + adicionais;
        const margem = utils.decimalBR((document.getElementById("id_margem_lucro_percentual") || {}).value);
        const precoSugerido = totalAposAdicionais * (1 + margem / 100);
        const precoManualInput = document.getElementById("id_preco_venda_manual");
        const precoVenda = precoManualInput && precoManualInput.value ? utils.decimalBR(precoManualInput.value) : precoSugerido;

        setResumo("custo_componentes", componentes);
        setResumo("custo_trabalho", trabalho);
        setResumo("subtotal_pre_adicionais", custoProducao);
        setResumo("total_adicionais", adicionais);
        setResumo("subtotal_pos_adicionais", totalAposAdicionais);
        setResumo("preco_sugerido", precoSugerido);
        setResumo("preco_venda", precoVenda);
    }

    // Campos que mexem no resumo sem serem linhas (adicionais %, margem, preço manual):
    // o módulo comum cuida só das linhas, então o recálculo do resumo fica aqui.
    function bindEventosResumo() {
        if (document.body.dataset.produtoResumoEventosReady) {
            return;
        }
        document.body.dataset.produtoResumoEventosReady = "1";
        const naoLinha = 'input[name$="-percentual"], #id_margem_lucro_percentual, #id_preco_venda_manual';
        ["input", "change"].forEach((evento) => {
            document.addEventListener(evento, function (event) {
                if (event.target && event.target.matches && event.target.matches(naoLinha)) {
                    recalcularResumo();
                }
            });
        });
    }

    document.addEventListener("DOMContentLoaded", () => {
        if (!ehFormularioDeProduto()) {
            return;
        }
        moverResumoParaFinal();
        linhas.bindEventosDelegados();
        bindEventosResumo();
        linhas.bindLinhas();
        recalcularResumo();
        linhas.monitorar();

        if (window.django && window.django.jQuery) {
            window.django.jQuery(document).on("formset:added select2:select change", function () {
                moverResumoParaFinal();
                linhas.bindLinhas();
                recalcularResumo();
            });
        }
    });
})();
