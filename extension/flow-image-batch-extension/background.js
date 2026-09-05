let activeRun = null;
const GENERATION_DELAY_MS = 90_000;

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function sendToTab(tabId, message) {
  return chrome.tabs.sendMessage(tabId, message);
}

function debug(tabId, method, params = {}) {
  return chrome.debugger.sendCommand({ tabId }, method, params);
}

async function ensureContentScript(tabId) {
  try {
    const result = await sendToTab(tabId, { type: 'flow:ping' });
    if (result?.ok) return;
  } catch (_) {
    // The tab was already open when the extension was installed or reloaded.
  }
  await chrome.scripting.executeScript({ target: { tabId }, files: ['content.js'] });
  const result = await sendToTab(tabId, { type: 'flow:ping' });
  if (!result?.ok) throw new Error('Could not connect to the Google Flow page.');
}

async function typeTrustedText(tabId, text) {
  await debug(tabId, 'Input.dispatchKeyEvent', {
    type: 'rawKeyDown', key: 'Control', code: 'ControlLeft', windowsVirtualKeyCode: 17
  });
  await debug(tabId, 'Input.dispatchKeyEvent', {
    type: 'keyDown', key: 'a', code: 'KeyA', windowsVirtualKeyCode: 65, modifiers: 2
  });
  await debug(tabId, 'Input.dispatchKeyEvent', {
    type: 'keyUp', key: 'a', code: 'KeyA', windowsVirtualKeyCode: 65, modifiers: 2
  });
  await debug(tabId, 'Input.dispatchKeyEvent', {
    type: 'keyUp', key: 'Control', code: 'ControlLeft', windowsVirtualKeyCode: 17
  });
  await debug(tabId, 'Input.dispatchKeyEvent', {
    type: 'keyDown', key: 'Backspace', code: 'Backspace', windowsVirtualKeyCode: 8
  });
  await debug(tabId, 'Input.dispatchKeyEvent', {
    type: 'keyUp', key: 'Backspace', code: 'Backspace', windowsVirtualKeyCode: 8
  });
  await debug(tabId, 'Input.insertText', { text });
}

async function clickTrusted(tabId, x, y) {
  await debug(tabId, 'Input.dispatchMouseEvent', {
    type: 'mousePressed', x, y, button: 'left', clickCount: 1
  });
  await debug(tabId, 'Input.dispatchMouseEvent', {
    type: 'mouseReleased', x, y, button: 'left', clickCount: 1
  });
}

function report(status) {
  activeRun = { ...activeRun, ...status };
  chrome.storage.local.set({ flowBatchRun: activeRun });
  chrome.runtime.sendMessage({ type: 'flow:status', run: activeRun }).catch(() => {});
}

function imageFilename(sceneId) {
  return `scene_${String(sceneId).padStart(2, '0')}.png`;
}

function openHandleDatabase() {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open('flow-image-batch', 1);
    request.onupgradeneeded = () => request.result.createObjectStore('handles');
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function getOutputDirectory() {
  const db = await openHandleDatabase();
  return new Promise((resolve, reject) => {
    const transaction = db.transaction('handles', 'readonly');
    const request = transaction.objectStore('handles').get('outputDirectory');
    request.onsuccess = () => resolve(request.result || null);
    request.onerror = () => reject(request.error);
  });
}

async function saveImageToFolder(sceneId, imageUrl) {
  const directory = await getOutputDirectory();
  if (!directory) throw new Error('Choose an output folder in the extension popup first.');
  if ((await directory.queryPermission({ mode: 'readwrite' })) !== 'granted') {
    throw new Error('Output-folder permission is no longer granted. Choose the folder again in the extension popup.');
  }
  const response = await fetch(imageUrl);
  if (!response.ok) throw new Error(`Could not retrieve the generated Flow image (${response.status}).`);
  const file = await directory.getFileHandle(imageFilename(sceneId), { create: true });
  const writable = await file.createWritable();
  await writable.write(await response.blob());
  await writable.close();
}

async function runBatch({ tabId, scenes }) {
  activeRun = { state: 'running', total: scenes.length, completed: 0, failures: [], currentSceneId: null };
  report({});
  await ensureContentScript(tabId);
  await chrome.debugger.attach({ tabId }, '1.3');

  try {
    for (const [sceneIndex, scene] of scenes.entries()) {
      report({ currentSceneId: scene.scene_id });
      const prepared = await sendToTab(tabId, { type: 'flow:preparePrompt' });
      if (!prepared?.ok) throw new Error(prepared?.error || 'Could not prepare Flow prompt.');

      await typeTrustedText(tabId, scene.image_prompt);
      const button = await sendToTab(tabId, {
        type: 'flow:waitForEnabledGenerateButtonPosition', timeoutMs: 300000
      });
      if (!button?.ok) throw new Error(button?.error || 'Could not locate the enabled Flow Create button.');
      await clickTrusted(tabId, button.x, button.y);

      const result = await sendToTab(tabId, {
        type: 'flow:waitForNewImage', priorImageIds: prepared.priorImageIds, timeoutMs: 180000
      });
      if (!result?.ok) throw new Error(result?.error || 'Flow did not return an image.');

      await saveImageToFolder(scene.scene_id, result.imageUrl);
      report({ completed: activeRun.completed + 1 });

      if (sceneIndex < scenes.length - 1) {
        report({
          state: 'waiting',
          currentSceneId: null,
          nextGenerationAt: Date.now() + GENERATION_DELAY_MS
        });
        await sleep(GENERATION_DELAY_MS);

        const ready = await sendToTab(tabId, {
          type: 'flow:waitUntilReadyForNextPrompt', timeoutMs: 300000
        });
        if (!ready?.ok) {
          throw new Error(ready?.error || 'Flow was not ready for the next prompt.');
        }
        report({ state: 'running', nextGenerationAt: null });
      }
    }
    report({ state: 'complete', currentSceneId: null, nextGenerationAt: null });
  } catch (error) {
    const sceneId = activeRun.currentSceneId;
    report({
      state: 'stopped',
      failures: [...activeRun.failures, { sceneId, error: error.message }],
      error: error.message
    });
  } finally {
    await chrome.debugger.detach({ tabId }).catch(() => {});
  }
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (message.type === 'flow:startBatch') {
    if (!sender.tab && !message.tabId) {
      sendResponse({ ok: false, error: 'Open Google Flow in the active tab first.' });
      return;
    }
    if (activeRun?.state === 'running' || activeRun?.state === 'waiting') {
      sendResponse({ ok: false, error: 'A batch is already running.' });
      return;
    }
    runBatch({ tabId: message.tabId, scenes: message.scenes });
    sendResponse({ ok: true });
    return;
  }

  if (message.type === 'flow:getStatus') {
    sendResponse({ ok: true, run: activeRun });
  }
});
