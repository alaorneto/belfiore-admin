(function () {
    function closestFormRow(element) {
        return (
            element.closest("tr") ||
            element.closest(".form-group") ||
            element.closest("fieldset") ||
            element.closest(".form-row") ||
            element.parentElement
        );
    }

    function closestInlineGroup(element) {
        return (
            element.closest(".inline-group") ||
            element.closest("[data-inline-formset]") ||
            element.closest(".formset") ||
            element.closest(".formset-wrapper") ||
            element.closest("fieldset") ||
            document
        );
    }

    function isTemplateElement(element) {
        if (!element) {
            return false;
        }

        var marker = (element.id || "") + " " + (element.name || "");
        return marker.indexOf("__prefix__") !== -1;
    }

    function isTemplateRow(row) {
        if (!row) {
            return false;
        }

        return Array.from(row.querySelectorAll("select, input, textarea")).some(isTemplateElement);
    }

    function fieldElements(scope, fieldName) {
        return scope.querySelectorAll(".field-" + fieldName + ", .column-" + fieldName);
    }

    function setElementVisibility(element, visible) {
        if (element) {
            element.style.display = visible ? "" : "none";
        }
    }

    function fieldColumnIndex(scope, fieldName) {
        var table = scope.querySelector("table");
        if (!table) {
            return -1;
        }

        var headerOrCell = table.querySelector(".field-" + fieldName + ", .column-" + fieldName);
        if (!headerOrCell || !headerOrCell.parentElement) {
            return -1;
        }

        return Array.prototype.indexOf.call(headerOrCell.parentElement.children, headerOrCell);
    }

    function setColumnByIndexVisibility(scope, fieldName, visible) {
        var table = scope.querySelector("table");
        var index = fieldColumnIndex(scope, fieldName);

        if (!table || index < 0) {
            return;
        }

        table.querySelectorAll("tr").forEach(function (row) {
            var cell = row.children[index];
            if (cell) {
                cell.style.display = visible ? "" : "none";
            }
        });
    }

    function setColumnVisibility(scope, fieldName, visible) {
        fieldElements(scope, fieldName).forEach(function (element) {
            element.style.display = visible ? "" : "none";
        });
        setColumnByIndexVisibility(scope, fieldName, visible);
    }

    function updateItemColumnHeading(scope) {
        fieldElements(scope, "ingrediente_apresentacao").forEach(function (element) {
            if (/^(TH|DIV)$/i.test(element.tagName) && !element.closest("tbody")) {
                element.textContent = "Item";
            }
        });
    }

    function ensureItemChoiceColumn(row) {
        if (!row || isTemplateRow(row)) {
            return;
        }

        var itemField = row.querySelector(".field-ingrediente_apresentacao");
        var consumivelField = row.querySelector(".field-consumivel_apresentacao");

        if (!itemField || !consumivelField || consumivelField.dataset.movedToItemColumn === "1") {
            return;
        }

        var ingredienteChoice = document.createElement("div");
        ingredienteChoice.className = "compra-item-choice compra-item-choice--ingrediente";
        while (itemField.firstChild) {
            ingredienteChoice.appendChild(itemField.firstChild);
        }
        itemField.appendChild(ingredienteChoice);

        var consumivelChoice = document.createElement("div");
        consumivelChoice.className = "compra-item-choice compra-item-choice--consumivel";
        while (consumivelField.firstChild) {
            consumivelChoice.appendChild(consumivelField.firstChild);
        }
        itemField.appendChild(consumivelChoice);

        consumivelField.dataset.movedToItemColumn = "1";
        setElementVisibility(consumivelField, false);
        initializeCompraItemSelect2(itemField);
    }

    function setFieldVisibility(container, fieldName, visible) {
        var field = container.querySelector(".field-" + fieldName);
        if (!field) {
            return;
        }
        field.style.display = visible ? "" : "none";

        if (visible) {
            initializeCompraItemSelect2(field);
        }

        var input = field.querySelector("select, input");
        if (input && !visible) {
            input.value = "";
            input.dispatchEvent(new Event("change", { bubbles: true }));
        }
    }

    function setDependentFieldsVisibility(container, visible) {
        [
            "identificador_lote",
            "quantidade",
            "quantidade_estoque",
            "preco_unitario",
            "data_validade",
            "total",
        ].forEach(function (fieldName) {
            setFieldVisibility(container, fieldName, visible);
        });
    }

    function visibleCompraItemRows(scope) {
        var rows = Array.from(scope.querySelectorAll("select[name$='-tipo_item'], select[name='tipo_item']")).map(function (tipoSelect) {
            return closestFormRow(tipoSelect);
        });

        return rows.filter(function (row, index) {
            var tipoSelect = row.querySelector("select[name$='-tipo_item'], select[name='tipo_item']");
            var deleteInput = row.querySelector("input[name$='-DELETE']");
            return rows.indexOf(row) === index && tipoSelect && !isTemplateElement(tipoSelect) && !isTemplateRow(row) && !(deleteInput && deleteInput.checked);
        });
    }

    function updateCompraItemColumns(scope) {
        var rows = visibleCompraItemRows(scope);
        var selectedTypes = rows
            .map(function (row) {
                var tipoSelect = row.querySelector("select[name$='-tipo_item'], select[name='tipo_item']");
                return tipoSelect ? tipoSelect.value : "";
            })
            .filter(function (value) {
                return value === "ingrediente" || value === "consumivel";
            });

        var hasAnyType = selectedTypes.length > 0;

        updateItemColumnHeading(scope);

        [
            "identificador_lote",
            "quantidade",
            "quantidade_estoque",
            "preco_unitario",
            "data_validade",
            "total",
        ].forEach(function (fieldName) {
            setColumnVisibility(scope, fieldName, hasAnyType);
        });

        setColumnVisibility(scope, "ingrediente_apresentacao", true);
        setColumnVisibility(scope, "consumivel_apresentacao", false);

        rows.forEach(function (row) {
            var tipoSelect = row.querySelector("select[name$='-tipo_item'], select[name='tipo_item']");
            updateCompraItemRow(tipoSelect);
        });
    }

    function updateCompraItemRow(tipoSelect) {
        if (!tipoSelect || isTemplateElement(tipoSelect)) {
            return;
        }

        var container = closestFormRow(tipoSelect);
        var tipo = tipoSelect.value;
        var hasTipo = tipo === "ingrediente" || tipo === "consumivel";
        ensureItemChoiceColumn(container);

        setElementVisibility(container.querySelector(".compra-item-choice--ingrediente"), tipo === "ingrediente");
        setElementVisibility(container.querySelector(".compra-item-choice--consumivel"), tipo === "consumivel");
        clearHiddenItemSelect(container, tipo);
        if (!hasTipo) {
            setElementVisibility(container.querySelector(".field-ingrediente_apresentacao"), false);
        } else {
            setElementVisibility(container.querySelector(".field-ingrediente_apresentacao"), true);
            initializeCompraItemSelect2(container.querySelector(".field-ingrediente_apresentacao"));
        }
        setDependentFieldsVisibility(container, hasTipo);
        updateCompraItemCalculatedFields(container);
    }

    function clearHiddenItemSelect(container, tipo) {
        var hiddenSelect = null;
        if (tipo === "ingrediente") {
            hiddenSelect = container.querySelector("select[name$='-consumivel_apresentacao']");
        } else if (tipo === "consumivel") {
            hiddenSelect = container.querySelector("select[name$='-ingrediente_apresentacao']");
        }

        if (hiddenSelect && hiddenSelect.value) {
            hiddenSelect.value = "";
            hiddenSelect.dispatchEvent(new Event("change", { bubbles: true }));
            if (window.django && django.jQuery) {
                django.jQuery(hiddenSelect).trigger("change");
            }
        }
    }

    function parseNumber(value) {
        if (!value) {
            return 0;
        }
        var normalized = String(value).replace("R$", "").trim();
        if (normalized.indexOf(",") !== -1) {
            normalized = normalized.replace(/\./g, "").replace(",", ".");
        } else if (/^\d{1,3}(\.\d{3})+$/.test(normalized)) {
            normalized = normalized.replace(/\./g, "");
        }
        return Number(normalized) || 0;
    }

    function parseDataNumber(value) {
        if (!value) {
            return 0;
        }
        return Number(String(value).replace(",", ".")) || 0;
    }

    function formatMoney(value) {
        var roundedToCents = Math.round(value * 100) / 100;
        var decimalPlaces = Math.abs(value - roundedToCents) > 0.0000001 ? 6 : 2;
        return value.toLocaleString("pt-BR", {
            currency: "BRL",
            maximumFractionDigits: decimalPlaces,
            minimumFractionDigits: decimalPlaces,
            style: "currency",
        });
    }

    function updateCompraItemTotal(row) {
        var quantidade = parseNumber((row.querySelector("input[name$='-quantidade']") || {}).value);
        var precoUnitario = parseNumber((row.querySelector("input[name$='-preco_unitario']") || {}).value);
        var total = row.querySelector(".field-total");

        if (total) {
            total.textContent = formatMoney(quantidade * precoUnitario);
        }
    }

    function formatQuantity(value) {
        return value.toLocaleString("pt-BR", {
            maximumFractionDigits: 3,
            minimumFractionDigits: 0,
        });
    }

    function selectedOption(select) {
        if (!select || select.selectedIndex < 0) {
            return null;
        }
        return select.options[select.selectedIndex];
    }

    function updateCompraItemStock(row) {
        var quantidade = parseNumber((row.querySelector("input[name$='-quantidade']") || {}).value);
        var tipoSelect = row.querySelector("select[name$='-tipo_item'], select[name='tipo_item']");
        var ingredienteSelect = row.querySelector("select[name$='-ingrediente_apresentacao']");
        var consumivelSelect = row.querySelector("select[name$='-consumivel_apresentacao']");
        var option = tipoSelect && tipoSelect.value === "consumivel" ? selectedOption(consumivelSelect) : selectedOption(ingredienteSelect);
        var stockCell = row.querySelector(".field-quantidade_estoque");

        if (!stockCell) {
            return;
        }

        if (!option || !option.value || !quantidade) {
            stockCell.textContent = "-";
            return;
        }

        var quantidadePorItem = parseDataNumber(option.dataset.estoqueQuantidade);
        var unidade = option.dataset.estoqueUnidade || "";
        stockCell.textContent = formatQuantity(quantidade * quantidadePorItem) + " " + unidade;
    }

    function updateCompraItemCalculatedFields(row) {
        updateCompraItemTotal(row);
        updateCompraItemStock(row);
    }

    function bindCompraItemCalculatedFields(root) {
        root.querySelectorAll(
            "input[name$='-quantidade'], input[name$='-preco_unitario'], " +
            "select[name$='-ingrediente_apresentacao'], select[name$='-consumivel_apresentacao']"
        ).forEach(function (input) {
            if (isTemplateElement(input) || input.dataset.compraItemTotalBound === "1") {
                return;
            }
            input.dataset.compraItemTotalBound = "1";
            input.addEventListener("input", function () {
                updateCompraItemCalculatedFields(closestFormRow(input));
            });
            input.addEventListener("change", function () {
                updateCompraItemCalculatedFields(closestFormRow(input));
            });
            if (window.django && django.jQuery && input.matches("select")) {
                django.jQuery(input).on("change select2:select select2:clear", function () {
                    updateCompraItemCalculatedFields(closestFormRow(input));
                });
            }
            updateCompraItemCalculatedFields(closestFormRow(input));
        });
    }

    function bindCompraItemDelegatedEvents(root) {
        if (root.dataset && root.dataset.compraItemDelegatedBound === "1") {
            return;
        }
        if (root.dataset) {
            root.dataset.compraItemDelegatedBound = "1";
        }

        root.addEventListener("change", function (event) {
            if (isTemplateElement(event.target)) {
                return;
            }
            if (event.target.matches("select[name$='-ingrediente_apresentacao'], select[name$='-consumivel_apresentacao']")) {
                updateCompraItemCalculatedFields(closestFormRow(event.target));
            }
        });

        if (window.django && django.jQuery) {
            django.jQuery(root).on(
                "change select2:select select2:clear",
                "select[name$='-ingrediente_apresentacao'], select[name$='-consumivel_apresentacao']",
                function (event) {
                    if (isTemplateElement(event.target)) {
                        return;
                    }
                    updateCompraItemCalculatedFields(closestFormRow(event.target));
                }
            );
        }
    }

    function normalizeAddedFormSelect2(root) {
        if (!window.django || !django.jQuery) {
            return;
        }

        django.jQuery(root)
            .find("select")
            .addBack("select")
            .each(function () {
                if (isTemplateElement(this)) {
                    return;
                }

                this.classList.remove("select2-hidden-accessible");
                this.removeAttribute("data-select2-id");
                this.removeAttribute("aria-hidden");
                this.removeAttribute("tabindex");

                Array.from(this.options).forEach(function (option) {
                    option.removeAttribute("data-select2-id");
                });
            });

        django.jQuery(root).find(".select2-container").remove();
    }

    function initializeCompraItemSelect2(root) {
        if (!window.django || !django.jQuery || !django.jQuery.fn.djangoCustomSelect2) {
            return;
        }

        django.jQuery(root)
            .find(".unfold-admin-autocomplete")
            .djangoCustomSelect2();
    }

    function bindCompraItemRows(root) {
        initializeCompraItemSelect2(root);
        bindCompraItemDelegatedEvents(document);

        root.querySelectorAll("select[name$='-tipo_item'], select[name='tipo_item']").forEach(function (tipoSelect) {
            if (isTemplateElement(tipoSelect) || tipoSelect.dataset.compraItemBound === "1") {
                return;
            }
            tipoSelect.dataset.compraItemBound = "1";
            var updateRowFields = function () {
                updateCompraItemColumns(closestInlineGroup(tipoSelect));
            };
            tipoSelect.addEventListener("change", updateRowFields);
            if (window.django && django.jQuery) {
                django.jQuery(tipoSelect).on("change", updateRowFields);
            }
            updateCompraItemColumns(closestInlineGroup(tipoSelect));
        });

        root.querySelectorAll("input[name$='-DELETE']").forEach(function (deleteInput) {
            if (isTemplateElement(deleteInput) || deleteInput.dataset.compraItemBound === "1") {
                return;
            }
            deleteInput.dataset.compraItemBound = "1";
            deleteInput.addEventListener("change", function () {
                updateCompraItemColumns(closestInlineGroup(deleteInput));
            });
        });

        bindCompraItemCalculatedFields(root);
    }

    document.addEventListener("DOMContentLoaded", function () {
        bindCompraItemRows(document);
    });

    document.addEventListener("formset:added", function (event) {
        normalizeAddedFormSelect2(event.target);
        bindCompraItemRows(event.target);
        updateCompraItemColumns(closestInlineGroup(event.target));
    });
})();
