(function () {
    const utils = window.GestaoAdmin;

    function closestField(labelOrInput) {
        let node = labelOrInput;
        while (node && node.parentElement) {
            if (node.classList && (node.classList.contains("form-row") || node.classList.contains("fieldBox"))) {
                return node;
            }
            node = node.parentElement;
        }
        return labelOrInput.parentElement;
    }

    function setupRendimento() {
        const quantidade = document.getElementById("id_rendimento_quantidade");
        const unidade = document.getElementById("id_rendimento_unidade");
        const unidadeLabel = document.querySelector('label[for="id_rendimento_unidade"]');
        if (!quantidade || !unidade || quantidade.dataset.receitaRendimentoReady) {
            return;
        }

        const quantidadeField = closestField(quantidade);
        const unidadeField = unidadeLabel ? closestField(unidadeLabel) : closestField(unidade);
        const quantidadeWidget = quantidade.closest(".relative") || quantidade.parentElement;
        const unidadeWidget = unidade.closest(".relative") || unidade.parentElement;
        const rendimentoRow = quantidadeField.closest(".form-row") || quantidadeField;
        const controls = document.createElement("div");
        controls.className = "receita-rendimento-controls";

        quantidadeField.classList.add("receita-rendimento-field");
        if (rendimentoRow) {
            rendimentoRow.classList.add("receita-rendimento-row");
        }
        quantidadeWidget.parentElement.insertBefore(controls, quantidadeWidget);
        controls.appendChild(quantidadeWidget);
        controls.appendChild(unidadeWidget);

        unidadeWidget.classList.add("receita-rendimento-unidade-widget");

        if (unidadeLabel) {
            unidadeLabel.remove();
        }
        if (unidadeField && unidadeField !== quantidadeField) {
            unidadeField.classList.add("receita-rendimento-unidade-field--hidden");
        }

        quantidade.dataset.receitaRendimentoReady = "1";
    }

    function setUnidade(row, unidade) {
        const cell = row && row.querySelector(".field-unidade_automatica");
        if (!cell) {
            return;
        }
        utils.displayElement(cell, "unidade", "receita").textContent = unidade || "-";
    }

    function setCusto(row, custo, pendente) {
        const cell = row && row.querySelector(".field-custo_formatado");
        if (!cell) {
            return;
        }
        const display = utils.displayElement(cell, "custo", "receita");
        display.innerHTML = pendente ? utils.pendenteBadge() : utils.moneyMarkup(custo || "-");
    }

    const LINHA_SELECTORS = 'select[name$="-ingrediente"], select[name$="-receita_base"], select[name$="-profissional"]';

    function tipoDoSelect(select) {
        if (select.name.endsWith("-ingrediente")) {
            return "ingrediente";
        }
        if (select.name.endsWith("-receita_base")) {
            return "receita";
        }
        if (select.name.endsWith("-profissional")) {
            return "profissional";
        }
        return null;
    }

    // O ciclo das linhas vem do módulo comum linhas-live.js; aqui só renderizamos.
    const linhas = utils.linhasLive({
        namespace: "receita",
        selectors: LINHA_SELECTORS,
        tipoDoSelect: tipoDoSelect,
        aplicar: function (row, data) {
            if (data) {
                setUnidade(row, data.unidade);
                setCusto(row, data.custo, data.pendente);
            } else {
                setUnidade(row, "-");
                setCusto(row, "-", false);
            }
        },
        limpar: function (row) {
            setUnidade(row, "-");
            setCusto(row, "-");
        },
    });

    document.addEventListener("DOMContentLoaded", () => {
        setupRendimento();
        linhas.bindEventosDelegados();
        linhas.bindLinhas();
        linhas.monitorar();

        if (window.django && window.django.jQuery) {
            window.django.jQuery(document).on("formset:added select2:select change", function (event) {
                setupRendimento();
                linhas.bindEventosDelegados();
                linhas.bindLinhas();
                linhas.atualizarLinhasAlteradas();
                if (event.target && event.target.matches && event.target.matches(`${LINHA_SELECTORS}, input[name$="-quantidade"], input[name$="-horas"]`)) {
                    linhas.atualizarLinha(event.target.closest("tr"));
                }
            });
        }
    });
})();
