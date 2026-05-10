(function () {
    const loteFields = {
        ingrediente: "lote_ingrediente",
        consumivel: "lote_consumivel",
        receita: "lote_receita",
        produto: "lote_produto",
    };

    function fieldRow(fieldName) {
        const field = document.querySelector(`[name="${fieldName}"]`);
        if (!field) {
            return null;
        }
        return (
            field.closest(`.field-${fieldName}`) ||
            field.closest(".form-row") ||
            field.closest(".form-group") ||
            field.parentElement
        );
    }

    function estoqueField() {
        return document.querySelector("[data-perda-estoque-atual]");
    }

    function setVisible(element, visible) {
        if (element) {
            element.style.display = visible ? "" : "none";
        }
    }

    function selectedTipo() {
        const tipo = document.querySelector("[data-perda-tipo]");
        return tipo ? tipo.value : "";
    }

    function loteSelect(tipo) {
        const fieldName = loteFields[tipo];
        return fieldName ? document.querySelector(`[name="${fieldName}"]`) : null;
    }

    function atualizarVisibilidade(clearHidden) {
        const tipo = selectedTipo();
        Object.entries(loteFields).forEach(([fieldTipo, fieldName]) => {
            const visible = fieldTipo === tipo;
            const field = document.querySelector(`[name="${fieldName}"]`);
            setVisible(fieldRow(fieldName), visible);
            if (clearHidden && !visible && field && field.value) {
                field.value = "";
                field.dispatchEvent(new Event("change", { bubbles: true }));
            }
        });
        atualizarEstoqueAtual();
    }

    async function atualizarEstoqueAtual() {
        const tipo = selectedTipo();
        const select = loteSelect(tipo);
        const estoque = estoqueField();
        const estoqueRow = estoque
            ? estoque.closest(".field-estoque_atual") || estoque.closest(".form-row") || estoque.closest(".form-group")
            : null;

        if (!estoque) {
            return;
        }
        if (!tipo || !select || !select.value) {
            estoque.value = "";
            setVisible(estoqueRow, false);
            return;
        }

        setVisible(estoqueRow, true);
        estoque.value = "Buscando...";
        try {
            const response = await fetch(`/admin/gestao/perda-lote/${tipo}/${select.value}/`, {
                headers: { "X-Requested-With": "XMLHttpRequest" },
            });
            const data = await response.json();
            estoque.value = data.estoque || "-";
        } catch (error) {
            estoque.value = "-";
        }
    }

    function init() {
        const tipo = document.querySelector("[data-perda-tipo]");
        if (!tipo) {
            return;
        }

        tipo.addEventListener("change", function () {
            atualizarVisibilidade(true);
        });
        if (window.django && window.django.jQuery) {
            window.django.jQuery(tipo).on("change select2:select select2:clear", function () {
                atualizarVisibilidade(true);
            });
        }

        Object.values(loteFields).forEach((fieldName) => {
            const field = document.querySelector(`[name="${fieldName}"]`);
            if (field) {
                field.addEventListener("change", atualizarEstoqueAtual);
                if (window.django && window.django.jQuery) {
                    window.django.jQuery(field).on("change select2:select select2:clear", atualizarEstoqueAtual);
                }
            }
        });

        atualizarVisibilidade(false);
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", init);
    } else {
        init();
    }
})();
