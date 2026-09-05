# Flow Image Batch Downloader

Loads a scene-plan JSON file, submits its `image_prompt` fields to an open Google Flow project, and saves each new Flow image as `scene_01.png`, `scene_02.png`, and so on.

## Install

1. In Chrome, open `chrome://extensions`.
2. Enable **Developer mode**.
3. Click **Load unpacked** and select this folder.
4. Open a Google Flow project at `https://flow.google.com/` and set the desired model and image settings manually.
5. Open the extension and click **Choose output folder** once. Select your project's existing `images` folder.
6. Select the scene-plan JSON, and keep **Scenes to run** set to `1` for the first test.

Chrome will ask to allow debugging of the Flow tab. This permission is needed because Flow only enables Create after trusted browser text input.
The same permission lets the extension use a browser-level mouse click on Flow's enabled Create button.

The extension injects its Flow helper automatically, including if the Flow tab was already open when you installed the extension.

## Notes

- Keep the Flow tab open and visible while a run is active.
- The extension tracks Flow media IDs in generated-image URLs; older images in the project are ignored.
- Images are written directly into the chosen folder, so there is no per-image Save As dialog.
- After saving an image, the extension waits 90 seconds before preparing the next generation. It skips this delay after the final scene.
- After each download, it waits up to five minutes for the empty `What do you want to create?` editor and its Create control. After entering the next prompt, it waits for Create to become enabled before clicking it.
- It stops on the first failure and reports the scene ID so you can retry from that scene.
- It does not bypass Flow credit, rate-limit, or policy controls.
