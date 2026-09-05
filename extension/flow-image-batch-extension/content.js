const PROMPT_SELECTORS = [
  'flow-rich-text-editor .ProseMirror[contenteditable="true"]',
  '.prosemirror-editor .ProseMirror[contenteditable="true"]',
  '[role="textbox"][data-slate-editor="true"]'
];
const PROMPT_PLACEHOLDER = 'What do you want to create?';

function promptEditorWithExpectedPlaceholder() {
  const editors = [...document.querySelectorAll(PROMPT_SELECTORS.join(','))];
  return editors.find((editor) => {
    const container = editor.closest('flow-rich-text-editor, .prosemirror-editor') || editor;
    const placeholders = container.querySelectorAll(
      '[data-slate-placeholder="true"], .prosemirror-placeholder'
    );
    return [...placeholders].some(
      (placeholder) => placeholder.textContent.trim() === PROMPT_PLACEHOLDER
    );
  });
}

function generatedImages() {
  const selector = [
    'img[alt="Generated image"]',
    '[data-tile-id] img[src]',
    'img[src*="media.getMediaUrlRedirect"]',
    'img[src*="flow-content.google"]'
  ].join(',');

  const generated = [...document.querySelectorAll(selector)]
    .map((image) => ({
      id: image.closest('[data-tile-id]')?.dataset.tileId ||
        new URL(image.currentSrc || image.src, location.href).searchParams.get('name') ||
        image.currentSrc || image.src,
      image
    }))
    .filter(({ id, image }) => id && image.src);

  return [...new Map(generated.map((entry) => [entry.id, entry])).values()];
}

function generateButton() {
  const labelled = document.querySelector(
    'flow-generate-icon-button button[aria-label="Start generation"], ' +
    'button[aria-label="Start generation"]'
  );
  if (labelled && labelled.textContent.trim().includes('Create')) return labelled;

  return [...document.querySelectorAll('button')].find((button) =>
    [...button.querySelectorAll('mat-icon, i')]
      .some((icon) => icon.textContent.trim() === 'arrow_forward') &&
    [...button.querySelectorAll('span')]
      .some((span) => span.textContent.trim() === 'Create')
  );
}

function enabledGenerateButton() {
  const button = generateButton();
  if (!button || button.disabled || button.getAttribute('aria-disabled') === 'true') return null;
  return button;
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message.type === 'flow:ping') {
    sendResponse({ ok: true });
    return;
  }

  if (message.type === 'flow:preparePrompt') {
    const prompt = promptEditorWithExpectedPlaceholder();
    if (!prompt) {
      sendResponse({ ok: false, error: 'The empty Flow prompt editor was not found.' });
      return;
    }
    prompt.focus();
    sendResponse({
      ok: true,
      priorImageIds: generatedImages().map(({ id }) => id)
    });
    return;
  }

  if (message.type === 'flow:waitUntilReadyForNextPrompt') {
    const timeoutMs = message.timeoutMs || 300000;
    (async () => {
      const started = Date.now();
      while (Date.now() - started < timeoutMs) {
        if (promptEditorWithExpectedPlaceholder() && enabledGenerateButton()) {
          sendResponse({ ok: true });
          return;
        }
        await sleep(750);
      }
      sendResponse({
        ok: false,
        error: `Timed out after ${Math.round(timeoutMs / 60000)} minutes waiting for the empty Flow prompt editor and enabled Create control.`
      });
    })();
    return true;
  }

  if (message.type === 'flow:waitForEnabledGenerateButtonPosition') {
    const timeoutMs = message.timeoutMs || 300000;
    (async () => {
      const started = Date.now();
      while (Date.now() - started < timeoutMs) {
        const button = enabledGenerateButton();
        if (button) {
          button.scrollIntoView({ block: 'nearest', inline: 'nearest' });
          const rect = button.getBoundingClientRect();
          sendResponse({ ok: true, x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 });
          return;
        }
        await sleep(250);
      }
      sendResponse({ ok: false, error: 'Timed out waiting for the Flow Create button to become enabled.' });
    })();
    return true;
  }

  if (message.type === 'flow:waitForNewImage') {
    const before = new Set(message.priorImageIds || []);
    const timeoutMs = message.timeoutMs || 180000;
    (async () => {
      const started = Date.now();
      while (Date.now() - started < timeoutMs) {
        const generated = generatedImages().find(({ id }) => !before.has(id));
        if (generated) {
          sendResponse({ ok: true, imageId: generated.id, imageUrl: generated.image.src });
          return;
        }
        await sleep(750);
      }
      sendResponse({ ok: false, error: 'Timed out waiting for a new generated image.' });
    })();
    return true;
  }
});
