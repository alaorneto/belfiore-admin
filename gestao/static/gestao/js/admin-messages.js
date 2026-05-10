(function () {
    function isDeleteBlockedMessage(element) {
        var text = (element.textContent || "").toLowerCase();
        return (
            element.className.indexOf("belfiore-delete-blocked") !== -1 ||
            (text.indexOf("não foi possível excluir") !== -1 && text.indexOf("já foi utilizado") !== -1)
        );
    }

    function enhanceDeleteBlockedMessages() {
        var candidates = document.querySelectorAll(".messagelist li, [class*='message'], [role='alert']");
        candidates.forEach(function (message) {
            if (!isDeleteBlockedMessage(message) || message.dataset.belfioreDeleteBlocked) {
                return;
            }
            message.dataset.belfioreDeleteBlocked = "1";
            message.classList.add("belfiore-delete-blocked-toast");

            if (!message.querySelector(".belfiore-delete-blocked-toast__icon")) {
                var icon = document.createElement("span");
                icon.className = "material-symbols-outlined belfiore-delete-blocked-toast__icon";
                icon.setAttribute("aria-hidden", "true");
                icon.textContent = "warning";
                message.prepend(icon);
            }

            window.setTimeout(function () {
                message.classList.add("belfiore-message-is-hiding");
                window.setTimeout(function () {
                    message.remove();
                }, 350);
            }, 30000);
        });
    }

    function translateUnfoldFilterUi() {
        var placeholderMap = {
            "Type to search": "Digite para buscar",
            "Search": "Buscar",
            "Search…": "Buscar...",
            "Search...": "Buscar...",
            "Value": "Valor",
            "From": "De",
            "To": "Até",
            "Date from": "Data inicial",
            "Date to": "Data final",
            "Time": "Hora"
        };

        document.querySelectorAll("input[placeholder], textarea[placeholder]").forEach(function (field) {
            var translated = placeholderMap[field.getAttribute("placeholder")];
            if (translated) {
                field.setAttribute("placeholder", translated);
            }
        });

        var textMap = {
            "Filters": "Filtros",
            "Apply Filters": "Aplicar filtros",
            "Reset filters": "Limpar filtros",
            "Clear all filters": "Limpar todos os filtros",
            "Hide counts": "Ocultar contagem",
            "Show counts": "Mostrar contagem",
            "Select action": "Selecione uma ação",
            "Select value": "Selecione",
            "Searching...": "Buscando...",
            "Searching…": "Buscando...",
            "Loading more results...": "Carregando mais resultados...",
            "Loading more results…": "Carregando mais resultados...",
            "The results could not be loaded.": "Os resultados não puderam ser carregados.",
            "Please enter 1 or more characters": "Digite 1 ou mais caracteres",
            "Remove all items": "Remover todos os itens",
            "Welcome back to": "Bem-vindo de volta ao",
            "You have been successfully logged out from the administration": "Você saiu da administração com sucesso",
            "Thanks for spending some quality time with the web site today.": "Obrigado por passar algum tempo de qualidade com o site hoje.",
            "Light": "Claro",
            "Dark": "Escuro",
            "System": "Sistema",
            "Log in": "Entrar",
            "Log in again": "Entrar novamente",
            "Forgotten your password or username?": "Esqueceu sua senha ou usuário?",
            "No results found": "Nenhum resultado encontrado",
            "This page yielded no results.": "Esta página não retornou resultados."
        };

        document.querySelectorAll("button, a, span, p, div, h1, h2, h3, th, td, label").forEach(function (element) {
            if (element.children.length > 0) {
                return;
            }

            var text = (element.textContent || "").trim();
            if (textMap[text]) {
                element.textContent = textMap[text];
            } else if (text.indexOf("By ") === 0) {
                element.textContent = "Por " + text.slice(3);
            }
        });

        document.querySelectorAll("option").forEach(function (option) {
            var text = (option.textContent || "").trim();
            if (textMap[text]) {
                option.textContent = textMap[text];
            }
        });
    }

    function configureSelect2Language() {
        var $ = window.django && window.django.jQuery;
        if (!$ || !$.fn || !$.fn.select2 || !$.fn.select2.defaults) {
            return;
        }

        $.fn.select2.defaults.set("language", {
            errorLoading: function () {
                return "Os resultados não puderam ser carregados.";
            },
            inputTooLong: function (args) {
                var remaining = args.input.length - args.maximum;
                return "Apague " + remaining + " caractere" + (remaining === 1 ? "" : "s") + ".";
            },
            inputTooShort: function (args) {
                var remaining = args.minimum - args.input.length;
                return "Digite " + remaining + " ou mais caractere" + (remaining === 1 ? "" : "s") + ".";
            },
            loadingMore: function () {
                return "Carregando mais resultados...";
            },
            maximumSelected: function (args) {
                return "Você só pode selecionar " + args.maximum + " item" + (args.maximum === 1 ? "" : "s") + ".";
            },
            noResults: function () {
                return "Nenhum resultado encontrado";
            },
            searching: function () {
                return "Buscando...";
            },
            removeAllItems: function () {
                return "Remover todos os itens";
            }
        });
    }

    function startTranslationObserver() {
        if (!window.MutationObserver) {
            return;
        }
        var observer = new MutationObserver(function () {
            translateUnfoldFilterUi();
            configureSelect2Language();
        });
        observer.observe(document.documentElement, {
            childList: true,
            subtree: true,
            characterData: true
        });
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", function () {
            configureSelect2Language();
            enhanceDeleteBlockedMessages();
            translateUnfoldFilterUi();
            startTranslationObserver();
        });
    } else {
        configureSelect2Language();
        enhanceDeleteBlockedMessages();
        translateUnfoldFilterUi();
        startTranslationObserver();
    }

    document.addEventListener("click", function () {
        configureSelect2Language();
        window.setTimeout(translateUnfoldFilterUi, 50);
    });
})();
