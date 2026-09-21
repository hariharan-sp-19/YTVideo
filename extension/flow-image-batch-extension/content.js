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
  const editor = promptEditorWithExpectedPlaceholder();
  if (!editor) return null;

  const composer = editor.closest(
    'form, flow-prompt-input, flow-prompt-editor, [class*="prompt"], [class*="composer"]'
  ) || editor.parentElement?.parentElement?.parentElement || document;
  const buttons = [...composer.querySelectorAll('button')];

  return buttons.find((button) => {
    const accessibleName = [
      button.getAttribute('aria-label'),
      button.getAttribute('title'),
      button.textContent
    ].filter(Boolean).join(' ').trim().toLowerCase();
    const icons = [...button.querySelectorAll('mat-icon, i, [class*="icon"]')]
      .map((icon) => icon.textContent.trim().toLowerCase());
    const isSubmit =
      /start generation|generate|submit|send/.test(accessibleName) ||
      accessibleName === 'create' &&
        icons.some((icon) => ['arrow_forward', 'arrow_upward', 'send'].includes(icon));
    const isMenu =
      button.getAttribute('aria-haspopup') === 'dialog' ||
      icons.some((icon) => ['add', 'add_2'].includes(icon));
    return isSubmit && !isMenu;
  }) || [...document.querySelectorAll('button')].find((button) => {
    const label = (button.getAttribute('aria-label') || '').trim().toLowerCase();
    return ['start generation', 'generate', 'submit prompt', 'send prompt'].includes(label);
  }) || null;
}

function enabledGenerateButton() {
  const button = generateButton();
  if (
    !button ||
    button.disabled ||
    button.getAttribute('aria-disabled') === 'true' ||
    getComputedStyle(button).pointerEvents === 'none'
  ) return null;
  const rect = button.getBoundingClientRect();
  if (!rect.width || !rect.height) return null;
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
