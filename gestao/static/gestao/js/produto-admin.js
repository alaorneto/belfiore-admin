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
        const cell = row && row.querySelector(".field-custo_formatado, .field-valor_formatado");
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

    function campoQuantidade(row, tipo) {
        if (tipo === "profissional") {
            return row && row.querySelector('input[name$="-horas"]');
        }
        return row && row.querySelector('input[name$="-quantidade"]');
    }

    function seletorPrincipal(row) {
        return row && row.querySelector(LINHA_SELECTORS);
    }

    async function atualizarLinha(row) {
        const select = seletorPrincipal(row);
        const tipo = select ? tipoDoSelect(select) : null;
        if (!row || !select || !tipo) {
            return;
        }

        if (!select.value) {
            setCell(row, ".field-unidade_automatica", "unidade", "-");
            setCusto(row, "-");
            recalcularResumo();
            return;
        }

        const quantidade = campoQuantidade(row, tipo);
        const params = new URLSearchParams();
        if (quantidade && quantidade.value) {
            params.set("quantidade", quantidade.value);
        }
        const url = `/admin/gestao/unidade/${tipo}/${select.value}/${params.toString() ? `?${params}` : ""}`;

        try {
            const response = await fetch(url, {headers: {"X-Requested-With": "XMLHttpRequest"}});
            if (!response.ok) {
                throw new Error("Não foi possível carregar a linha.");
            }
            const data = await response.json();
            setCell(row, ".field-unidade_automatica", "unidade", data.unidade);
            setCusto(row, data.custo, data.pendente);
        } catch (error) {
            setCell(row, ".field-unidade_automatica", "unidade", "-");
            setCusto(row, "-", false);
        }
        recalcularResumo();
    }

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
            const valorCell = row.querySelector(".field-valor_formatado");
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

    function bindLinhas() {
        document.querySelectorAll(LINHA_SELECTORS).forEach((select) => {
            if (select.dataset.produtoLinhaReady) {
                return;
            }
            const row = select.closest("tr");
            const quantidade = campoQuantidade(row, tipoDoSelect(select));
            select.dataset.produtoLinhaReady = "1";
            select.addEventListener("change", () => atualizarLinha(row));
            if (quantidade && !quantidade.dataset.produtoLinhaReady) {
                quantidade.dataset.produtoLinhaReady = "1";
                quantidade.addEventListener("input", () => atualizarLinha(row));
                quantidade.addEventListener("change", () => atualizarLinha(row));
            }
            if (select.value) {
                atualizarLinha(row);
            }
        });
    }

    function bindEventosDelegados() {
        if (document.body.dataset.produtoEventosDelegadosReady) {
            return;
        }
        document.body.dataset.produtoEventosDelegadosReady = "1";

        document.addEventListener("input", function (event) {
            if (!event.target || !event.target.matches) {
                return;
            }
            if (event.target.matches('input[name$="-quantidade"], input[name$="-horas"]')) {
                atualizarLinha(event.target.closest("tr"));
            }
            if (event.target.matches('input[name$="-percentual"], #id_margem_lucro_percentual, #id_preco_venda_manual')) {
                recalcularResumo();
            }
        });

        document.addEventListener("change", function (event) {
            if (!event.target || !event.target.matches) {
                return;
            }
            if (event.target.matches(`${LINHA_SELECTORS}, input[name$="-quantidade"], input[name$="-horas"]`)) {
                atualizarLinha(event.target.closest("tr"));
            }
            if (event.target.matches('input[name$="-percentual"], #id_margem_lucro_percentual, #id_preco_venda_manual')) {
                recalcularResumo();
            }
        });
    }

    function monitorarLinhas() {
        if (document.body.dataset.produtoMonitorReady) {
            return;
        }
        document.body.dataset.produtoMonitorReady = "1";
        window.setInterval(() => {
            bindLinhas();
            recalcularResumo();
        }, 500);
    }

    document.addEventListener("DOMContentLoaded", () => {
        if (!ehFormularioDeProduto()) {
            return;
        }
        moverResumoParaFinal();
        bindEventosDelegados();
        bindLinhas();
        recalcularResumo();
        monitorarLinhas();

        if (window.django && window.django.jQuery) {
            window.django.jQuery(document).on("formset:added select2:select change", function () {
                moverResumoParaFinal();
                bindLinhas();
                recalcularResumo();
            });
        }
    });
})();
