const fileInput = document.querySelector('#file');
const folderButton = document.querySelector('#folder');
const folderStatus = document.querySelector('#folder-status');
const startInput = document.querySelector('#start');
const limitInput = document.querySelector('#limit');
const runButton = document.querySelector('#run');
const status = document.querySelector('#status');
let plan = null;

function openHandleDatabase() {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open('flow-image-batch', 1);
    request.onupgradeneeded = () => request.result.createObjectStore('handles');
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function saveOutputDirectory(directory) {
  const db = await openHandleDatabase();
  await new Promise((resolve, reject) => {
    const transaction = db.transaction('handles', 'readwrite');
    transaction.objectStore('handles').put(directory, 'outputDirectory');
    transaction.oncomplete = resolve;
    transaction.onerror = () => reject(transaction.error);
  });
}

async function loadOutputDirectory() {
  const db = await openHandleDatabase();
  return new Promise((resolve, reject) => {
    const request = db.transaction('handles', 'readonly').objectStore('handles').get('outputDirectory');
    request.onsuccess = () => resolve(request.result || null);
    request.onerror = () => reject(request.error);
  });
}

function show(value) {
  status.textContent = typeof value === 'string' ? value : JSON.stringify(value, null, 2);
}

function isGoogleFlowUrl(value) {
  try {
    const url = new URL(value);
    if (url.protocol !== 'https:') return false;
    return url.hostname === 'flow.google.com';
  } catch (_) {
    return false;
  }
}

fileInput.addEventListener('change', async () => {
  const file = fileInput.files[0];
  if (!file) return;
  try {
    const parsed = JSON.parse(await file.text());
    if (!Array.isArray(parsed.scenes) || parsed.scenes.some((s) => !s.scene_id || !s.image_prompt)) {
      throw new Error('Expected scenes with scene_id and image_prompt fields.');
    }
    plan = parsed;
    runButton.disabled = false;
    show(`Loaded ${plan.scenes.length} scenes. Default is a one-scene test.`);
  } catch (error) {
    plan = null;
    runButton.disabled = true;
    show(`Invalid JSON: ${error.message}`);
  }
});

folderButton.addEventListener('click', async () => {
  try {
    const directory = await window.showDirectoryPicker({ mode: 'readwrite' });
    await saveOutputDirectory(directory);
    folderStatus.textContent = `Images folder: ${directory.name}`;
  } catch (error) {
    if (error.name !== 'AbortError') folderStatus.textContent = `Folder error: ${error.message}`;
  }
});

runButton.addEventListener('click', async () => {
  const start = Number(startInput.value || 1);
  const limit = Number(limitInput.value || 1);
  const scenes = plan.scenes.filter((scene) => scene.scene_id >= start).slice(0, limit);
  if (!scenes.length) return show('No scenes match that starting scene.');

  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!isGoogleFlowUrl(tab?.url)) {
    return show(`Open your Google Flow project, then reopen this popup. Active page: ${tab?.url || 'unknown'}`);
  }
  const result = await chrome.runtime.sendMessage({ type: 'flow:startBatch', tabId: tab.id, scenes });
  show(result.ok ? `Started ${scenes.length} scene(s). Keep the Flow tab open.` : result.error);
});

chrome.runtime.onMessage.addListener((message) => {
  if (message.type === 'flow:status') show(message.run);
});

chrome.runtime.sendMessage({ type: 'flow:getStatus' }).then((result) => {
  if (result?.run) show(result.run);
});

loadOutputDirectory().then((directory) => {
  if (directory) folderStatus.textContent = `Images folder: ${directory.name}`;
});
