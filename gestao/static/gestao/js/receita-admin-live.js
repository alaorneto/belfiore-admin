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

    function campoQuantidade(row, tipo) {
        if (tipo === "profissional") {
            return row && row.querySelector('input[name$="-horas"]');
        }
        return row && row.querySelector('input[name$="-quantidade"]');
    }

    function seletorPrincipal(row) {
        return row && row.querySelector('select[name$="-ingrediente"], select[name$="-receita_base"], select[name$="-profissional"]');
    }

    async function atualizarLinha(row) {
        const select = seletorPrincipal(row);
        if (!select) {
            return;
        }
        const tipo = tipoDoSelect(select);
        if (!tipo) {
            return;
        }

        if (!select.value) {
            setUnidade(row, "-");
            setCusto(row, "-");
            return;
        }

        const quantidade = campoQuantidade(row, tipo);
        const params = new URLSearchParams();
        if (quantidade && quantidade.value) {
            params.set("quantidade", quantidade.value);
        }
        const url = `/admin/gestao/unidade/${tipo}/${select.value}/${params.toString() ? `?${params}` : ""}`;

        try {
            const response = await fetch(url, {
                headers: {"X-Requested-With": "XMLHttpRequest"},
            });
            if (!response.ok) {
                throw new Error("Não foi possível carregar a linha.");
            }
            const data = await response.json();
            setUnidade(row, data.unidade);
            setCusto(row, data.custo, data.pendente);
        } catch (error) {
            setUnidade(row, "-");
            setCusto(row, "-", false);
        }
    }

    function bindLinhas() {
        document
            .querySelectorAll('select[name$="-ingrediente"], select[name$="-receita_base"], select[name$="-profissional"]')
            .forEach((select) => {
                const row = select.closest("tr");
                const quantidade = campoQuantidade(row, tipoDoSelect(select));
                if (select.dataset.receitaLinhaReady) {
                    return;
                }
                select.dataset.receitaLinhaReady = "1";
                select.addEventListener("change", () => atualizarLinha(row));
                if (quantidade && !quantidade.dataset.receitaLinhaReady) {
                    quantidade.dataset.receitaLinhaReady = "1";
                    quantidade.addEventListener("input", () => atualizarLinha(row));
                    quantidade.addEventListener("change", () => atualizarLinha(row));
                }
                if (select.value) {
                    atualizarLinha(row);
                }
            });
    }

    function bindEventosDelegados() {
        if (document.body.dataset.receitaEventosDelegadosReady) {
            return;
        }
        document.body.dataset.receitaEventosDelegadosReady = "1";

        document.addEventListener("input", function (event) {
            if (event.target && event.target.matches && event.target.matches('input[name$="-quantidade"], input[name$="-horas"]')) {
                atualizarLinha(event.target.closest("tr"));
            }
        });

        document.addEventListener("change", function (event) {
            if (event.target && event.target.matches && event.target.matches('select[name$="-ingrediente"], select[name$="-receita_base"], select[name$="-profissional"], input[name$="-quantidade"], input[name$="-horas"]')) {
                atualizarLinha(event.target.closest("tr"));
            }
        });
    }

    function atualizarLinhasAlteradas() {
        document
            .querySelectorAll('select[name$="-ingrediente"], select[name$="-receita_base"], select[name$="-profissional"]')
            .forEach((select) => {
                const row = select.closest("tr");
                const tipo = tipoDoSelect(select);
                const quantidade = campoQuantidade(row, tipo);
                const assinatura = [tipo || "", select.value || "", quantidade ? quantidade.value : ""].join("|");
                if (row && row.dataset.receitaLinhaAssinatura !== assinatura) {
                    row.dataset.receitaLinhaAssinatura = assinatura;
                    atualizarLinha(row);
                }
            });
    }

    function monitorarLinhas() {
        if (document.body.dataset.receitaMonitorReady) {
            return;
        }
        document.body.dataset.receitaMonitorReady = "1";
        atualizarLinhasAlteradas();
        window.setInterval(atualizarLinhasAlteradas, 500);
    }

    document.addEventListener("DOMContentLoaded", () => {
        setupRendimento();
        bindEventosDelegados();
        bindLinhas();
        monitorarLinhas();

        if (window.django && window.django.jQuery) {
            window.django.jQuery(document).on("formset:added select2:select change", function (event) {
                setupRendimento();
                bindEventosDelegados();
                bindLinhas();
                atualizarLinhasAlteradas();
                if (event.target && event.target.matches && event.target.matches('select[name$="-ingrediente"], select[name$="-receita_base"], select[name$="-profissional"], input[name$="-quantidade"], input[name$="-horas"]')) {
                    atualizarLinha(event.target.closest("tr"));
                }
            });
        }
    });
})();
