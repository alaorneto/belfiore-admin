"use strict";
{
  const $ = django.jQuery;
  const linguagemPtBr = {
    errorLoading: function () {
      return "Os resultados não puderam ser carregados.";
    },
    inputTooLong: function (args) {
      const remaining = args.input.length - args.maximum;
      return `Apague ${remaining} caractere${remaining === 1 ? "" : "s"}.`;
    },
    inputTooShort: function (args) {
      const remaining = args.minimum - args.input.length;
      return `Digite ${remaining} ou mais caractere${remaining === 1 ? "" : "s"}.`;
    },
    loadingMore: function () {
      return "Carregando mais resultados...";
    },
    maximumSelected: function (args) {
      return `Você só pode selecionar ${args.maximum} item${args.maximum === 1 ? "" : "s"}.`;
    },
    noResults: function () {
      return "Nenhum resultado encontrado";
    },
    searching: function () {
      return "Buscando...";
    },
    removeAllItems: function () {
      return "Remover todos os itens";
    },
  };

  if ($.fn.select2 && $.fn.select2.defaults) {
    $.fn.select2.defaults.set("language", linguagemPtBr);
  }

  $.fn.djangoCustomSelect2 = function () {
    $.each(this, function (i, element) {
      if (element.id.match(/__prefix__/)) {
        return;
      }

      if ($(element).hasClass("select2-hidden-accessible")) {
        return;
      }

      $(element).select2({ language: linguagemPtBr });
    });

    return this;
  };

  $.fn.djangoFilterSelect2 = function () {
    $.each(this, function (i, element) {
      $(element).select2({
        language: linguagemPtBr,
        ajax: {
          data: (params) => {
            return {
              term: params.term,
              page: params.page,
              app_label: element.dataset.appLabel,
              model_name: element.dataset.modelName,
              field_name: element.dataset.fieldName,
            };
          },
        },
      });
    });
    return this;
  };

  $(function () {
    $(".unfold-admin-autocomplete").djangoCustomSelect2();

    $(".unfold-filter-autocomplete").djangoFilterSelect2();
  });
}
