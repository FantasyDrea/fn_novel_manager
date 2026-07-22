(function() {
  'use strict';
  window.setRating = function(value) {
    document.getElementById('edit-rating-input').value = value;
    var stars = document.querySelectorAll('#edit-rating .star');
    stars.forEach(function(star, index) {
      if (index < value) { star.classList.remove('star-empty'); }
      else { star.classList.add('star-empty'); }
    });
  };
})();
