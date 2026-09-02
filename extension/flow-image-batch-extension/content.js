const PROMPT_SELECTOR = '[role="textbox"][data-slate-editor="true"]';
const PROMPT_PLACEHOLDER = 'What do you want to create?';

function promptEditorWithExpectedPlaceholder() {
  return [...document.querySelectorAll(PROMPT_SELECTOR)].find((editor) =>
    [...editor.querySelectorAll('[data-slate-placeholder="true"]')]
      .some((placeholder) => placeholder.textContent.trim() === PROMPT_PLACEHOLDER)
  );
}

function generatedImages() {
  return [...document.querySelectorAll('img[src*="/fx/api/trpc/media.getMediaUrlRedirect?name="]')]
    .map((image) => ({
      id: new URL(image.src, location.href).searchParams.get('name'),
      image
    }))
    .filter(({ id, image }) => id && image.src);
}

function generateButton() {
  return [...document.querySelectorAll('button')]
    .find((button) =>
      button.querySelector('i')?.textContent.trim() === 'arrow_forward' &&
      [...button.querySelectorAll('span')].some((span) => span.textContent.trim() === 'Create')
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
        if (promptEditorWithExpectedPlaceholder() && generateButton()) {
          sendResponse({ ok: true });
          return;
        }
        await sleep(750);
      }
      sendResponse({
        ok: false,
        error: `Timed out after ${Math.round(timeoutMs / 60000)} minutes waiting for the empty Flow prompt editor and Create control.`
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
