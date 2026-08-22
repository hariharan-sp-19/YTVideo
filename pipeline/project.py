from pathlib import Path
import json


APPLICATION_ROOT = Path(__file__).resolve().parent.parent
GLOBAL_CONFIG_FILE = APPLICATION_ROOT / "config.json"


class StoryProject:
    def __init__(self, project_path):
        self.root = Path(project_path).resolve()

        if not self.root.exists():
            raise FileNotFoundError(
                f"Project folder does not exist: {self.root}"
            )

        self.name = self.root.name

        # Required inputs
        self.story = self.root / "story.txt"
        self.config_file = GLOBAL_CONFIG_FILE

        # Generated directories
        self.audio_dir = self.root / "audio"
        self.timestamps_dir = self.root / "timestamps"
        self.scenes_dir = self.root / "scenes"
        self.images_dir = self.root / "images"
        self.final_dir = self.root / "final"

        # Generated files
        self.narration = self.audio_dir / "narration.wav"
        self.timestamps = self.timestamps_dir / "timestamps.json"
        self.scene_plan = self.scenes_dir / "scene_plan.json"
        self.final_video = self.final_dir / f"{self.name}.mp4"

        self.config = self._load_config()

    def _load_config(self):
        if not self.config_file.exists():
            raise FileNotFoundError(
                f"Missing config file: {self.config_file}"
            )

        with open(self.config_file, "r", encoding="utf-8") as f:
            return json.load(f)

    def validate(self):
        if not self.story.exists():
            raise FileNotFoundError(
                f"Missing story file: {self.story}"
            )

    def create_output_directories(self):
        for directory in (
            self.audio_dir,
            self.timestamps_dir,
            self.scenes_dir,
            self.images_dir,
            self.final_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)

    def get_config(self, section, key, default=None):
        return self.config.get(section, {}).get(key, default)
