const PROMPT_SELECTOR = '[role="textbox"][data-slate-editor="true"]';

function imageTiles() {
  return [...document.querySelectorAll('[data-tile-id]')]
    .filter((tile) => tile.querySelector('img[alt="Generated image"]'));
}

function generateButton() {
  return [...document.querySelectorAll('button')]
    .find((button) => button.querySelector('i')?.textContent.trim() === 'arrow_forward');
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
    const prompt = document.querySelector(PROMPT_SELECTOR);
    if (!prompt) {
      sendResponse({ ok: false, error: 'Flow prompt textbox was not found.' });
      return;
    }
    prompt.focus();
    sendResponse({
      ok: true,
      priorTileIds: imageTiles().map((tile) => tile.dataset.tileId)
    });
    return;
  }

  if (message.type === 'flow:getGenerateButtonPosition') {
    const button = generateButton();
    if (!button) {
      sendResponse({ ok: false, error: 'Flow Create button was not found.' });
      return;
    }
    if (button.getAttribute('aria-disabled') === 'true' || button.disabled) {
      sendResponse({ ok: false, error: 'Flow Create button is still disabled.' });
      return;
    }
    button.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    const rect = button.getBoundingClientRect();
    sendResponse({ ok: true, x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 });
    return;
  }

  if (message.type === 'flow:waitForNewImage') {
    const before = new Set(message.priorTileIds || []);
    const timeoutMs = message.timeoutMs || 180000;
    (async () => {
      const started = Date.now();
      while (Date.now() - started < timeoutMs) {
        const tile = imageTiles().find((candidate) => !before.has(candidate.dataset.tileId));
        const image = tile?.querySelector('img[alt="Generated image"]');
        if (tile && image?.src) {
          sendResponse({ ok: true, tileId: tile.dataset.tileId, imageUrl: image.src });
          return;
        }
        await sleep(750);
      }
      sendResponse({ ok: false, error: 'Timed out waiting for a new generated image.' });
    })();
    return true;
  }
});
