// Scripts for the institute causatives and verified variants pages
$(function () {
  $('#filters_form select[multiple]').selectpicker({ width: '100%' });

  [].slice.call(document.querySelectorAll('[data-bs-toggle="tooltip"]')).forEach(function (el) {
    new bootstrap.Tooltip(el);
  });

  // A new search starts from the first page
  $('#search_variants').on('click', function () {
    $('#page').val(1);
  });

  // Changing the sort order searches again, from the first page
  $('#sort').on('change', function () {
    $('#search_variants').trigger('click');
  });

  // Downloads don't leave the page, so don't show the page loading spinner
  $('.export-button').on('click', function () {
    $(globalThis).off('beforeunload');
  });
});
