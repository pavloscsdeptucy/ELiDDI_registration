/* Welcome page interactions: preview modals */
    (function () {
      const stepModal = document.getElementById('stepPreviewModal');
      const stepClose = document.getElementById('closeStepPreview');
      const stepTitle = document.getElementById('stepPreviewTitle');
      const stepSubtitle = document.getElementById('stepPreviewSubtitle');
      const previewPanels = {
        questionnaire: document.getElementById('questionnairePreview'),
        weekday: document.getElementById('weekdayPreview'),
        weekend: document.getElementById('weekendPreview')
      };
      const previewDetails = {
        questionnaire: ['Questionnaire', 'An example of the questionnaire participants will complete.'],
        weekday: ['Weekday diary', 'An example of the ELiDDI time diary for a weekday.'],
        weekend: ['Weekend diary', 'An example of the ELiDDI time diary for a weekend day.']
      };
      let previousStepFocus = null;

      document.querySelectorAll('.step-preview-button').forEach(button => {
        button.addEventListener('click', () => {
          const key = button.dataset.preview;
          if (!previewPanels[key]) return;
          previousStepFocus = document.activeElement;
          Object.values(previewPanels).forEach(panel => panel.hidden = true);
          previewPanels[key].hidden = false;
          stepTitle.textContent = previewDetails[key][0];
          stepSubtitle.textContent = previewDetails[key][1];
          stepModal.hidden = false;
          document.body.classList.add('day-preview-modal-open');
          stepClose.focus();
        });
      });

      function closeStepPreview() {
        stepModal.hidden = true;
        document.body.classList.remove('day-preview-modal-open');
        if (previousStepFocus) previousStepFocus.focus();
      }

      stepClose.addEventListener('click', closeStepPreview);
      stepModal.addEventListener('click', event => {
        if (event.target === stepModal) closeStepPreview();
      });
      document.addEventListener('keydown', event => {
        if (!stepModal.hidden && event.key === 'Escape') closeStepPreview();
      });
    })();
  
    (function () {
      const modal = document.getElementById('daySummaryPreview');
      const openButton = document.getElementById('openDayPreview');
      const closeButton = document.getElementById('closeDayPreview');
      let previouslyFocusedElement = null;

      function openPreview(event) {
        event.preventDefault();
        previouslyFocusedElement = document.activeElement;
        modal.hidden = false;
        document.body.classList.add('day-preview-modal-open');
        closeButton.focus();
      }

      function closePreview() {
        modal.hidden = true;
        document.body.classList.remove('day-preview-modal-open');
        if (previouslyFocusedElement) previouslyFocusedElement.focus();
      }

      openButton.addEventListener('click', openPreview);
      closeButton.addEventListener('click', closePreview);

      modal.addEventListener('click', function (event) {
        if (event.target === modal) closePreview();
      });

      document.addEventListener('keydown', function (event) {
        if (!modal.hidden && event.key === 'Escape') closePreview();
        if (!modal.hidden && event.key === 'Tab') {
          const focusable = modal.querySelectorAll('button:not([disabled]), a[href], input:not([disabled]), [tabindex]:not([tabindex="-1"])');
          const first = focusable[0];
          const last = focusable[focusable.length - 1];
          if (event.shiftKey && document.activeElement === first) {
            event.preventDefault();
            last.focus();
          } else if (!event.shiftKey && document.activeElement === last) {
            event.preventDefault();
            first.focus();
          }
        }
      });
    })();
  
