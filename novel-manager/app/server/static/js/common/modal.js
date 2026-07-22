(function() {
  'use strict';
  window.openModal = function(modalId) {
    var modal = document.getElementById(modalId);
    if (modal) { modal.classList.add('open'); document.body.style.overflow = 'hidden'; }
  };
  window.closeModal = function(modalId) {
    var modal = document.getElementById(modalId);
    if (modal) { modal.classList.remove('open'); document.body.style.overflow = ''; }
  };
  document.addEventListener('click', function(e) {
    if (e.target.classList.contains('modal-overlay') && e.target.classList.contains('open')) {
      e.target.classList.remove('open');
      document.body.style.overflow = '';
    }
  });
  document.addEventListener('keydown', function(e) {
    if (e.key === 'Escape') {
      document.querySelectorAll('.modal-overlay.open').forEach(function(m) {
        m.classList.remove('open');
        document.body.style.overflow = '';
      });
    }
  });
})();
