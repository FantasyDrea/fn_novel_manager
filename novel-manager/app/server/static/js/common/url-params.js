(function() {
  'use strict';
  window.updateSort = function(sortValue) {
    var url = new URL(window.location.href);
    url.searchParams.set('sort_by', sortValue);
    window.location.href = url.toString();
  };
  window.updateView = function(viewValue) {
    var url = new URL(window.location.href);
    url.searchParams.set('view', viewValue);
    window.location.href = url.toString();
  };
})();
