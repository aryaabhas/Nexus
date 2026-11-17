/**
 * MindPad AI Centered Command & Quick Prompt Controller
 * Handles Cmd+K / Ctrl+K keyboard shortcut and routes global queries
 * to the Pipeline Intelligence or Semantic Search.
 */

export function initCommandBar({ onQuerySubmit, onSwitchTab }) {
  const globalInput = document.getElementById('global-command-input');
  const globalRunBtn = document.getElementById('global-command-run-btn');

  if (!globalInput) return;

  // Global Ctrl+K / Cmd+K listener
  window.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
      e.preventDefault();
      globalInput.focus();
      globalInput.select();
    }
  });

  const triggerSearch = () => {
    const query = globalInput.value.trim();
    if (!query) {
      globalInput.focus();
      return;
    }

    // Default route: Switch to Pipeline Intelligence and run query
    if (onSwitchTab) {
      onSwitchTab('pipeline');
    }

    const pipelineInput = document.getElementById('pipeline-query-input');
    if (pipelineInput) {
      pipelineInput.value = query;
    }

    if (onQuerySubmit) {
      onQuerySubmit(query);
    }
  };

  if (globalRunBtn) {
    globalRunBtn.addEventListener('click', triggerSearch);
  }

  globalInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      triggerSearch();
    }
  });
}

