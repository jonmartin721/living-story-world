from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from typing import Dict, List, Optional


@dataclass
class Character:
    id: str
    name: str
    epithet: Optional[str] = None
    traits: List[str] = field(default_factory=list)
    description: Optional[str] = None
    looks: Optional[str] = None  # For illustrations: age, build, hair, face and clothes
    portrait: Optional[str] = None  # File in media/portraits
    drawn_from: Optional[str] = None  # The looks at that time
    previous_portrait: Optional[str] = None
    previous_looks: Optional[str] = None  # What they looked like with it
    visual_profile: Dict[str, str] = field(
        default_factory=dict
    )  # style tokens, palette hints
    status: Optional[str] = None  # Where they are and what is true for them now
    last_seen: Optional[int] = None  # Chapter number
    other_names: List[str] = field(default_factory=list)  # In what was written before a correction
    noted_as: List[str] = field(default_factory=list)  # Their names in the notes, once the reader has changed or joined them
    corrected: List[str] = field(default_factory=list)  # The fields the reader has changed
    joined: bool = False  # Whether the reader made two entries one

    @classmethod
    def from_dict(cls, data: "Character | dict") -> "Character":
        if isinstance(data, Character):
            return data
        return cls(**data)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Location:
    id: str
    name: str
    description: Optional[str] = None
    tags: List[str] = field(default_factory=list)
    other_names: List[str] = field(default_factory=list)
    noted_as: List[str] = field(default_factory=list)
    corrected: List[str] = field(default_factory=list)
    joined: bool = False

    @classmethod
    def from_dict(cls, data: "Location | dict") -> "Location":
        if isinstance(data, Location):
            return data
        return cls(**data)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Item:
    id: str
    name: str
    description: Optional[str] = None
    tags: List[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: "Item | dict") -> "Item":
        if isinstance(data, Item):
            return data
        return cls(**data)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Choice:
    id: str
    text: str
    description: Optional[str] = None

    @classmethod
    def from_dict(cls, data: "Choice | dict") -> "Choice":
        if isinstance(data, Choice):
            return data
        return cls(**data)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Chapter:
    number: int
    title: str
    filename: str
    summary: Optional[str] = None
    scene_prompt: Optional[str] = None
    image_prompt: Optional[str] = None  # Concise prompt optimized for image generation
    characters_in_scene: List[str] = field(default_factory=list)
    choices: List[Choice] = field(default_factory=list)
    selected_choice_id: Optional[str] = None
    own_choice: Optional[str] = None  # What the reader wrote should happen next, instead of a choice
    generated_at: Optional[str] = None  # ISO format timestamp
    text_model_used: Optional[str] = None  # Model used for text generation
    image_model_used: Optional[str] = None  # Model used for image generation
    entity_context: Optional[dict] = None  # Entity state immediately before generation
    scene_filename: Optional[str] = None  # None: legacy lookup; empty: no published image
    previous_scene: Optional[str] = None  # File of the picture before the latest "new picture"
    previous_image_model: Optional[str] = None  # What the previous picture was drawn with
    version: int = 1
    other_versions: List["ChapterVersion"] = field(default_factory=list)  # By version

    def __post_init__(self) -> None:
        self.choices = [Choice.from_dict(choice) for choice in self.choices]
        self.other_versions = [ChapterVersion.from_dict(version) for version in self.other_versions]

    @classmethod
    def from_dict(cls, data: "Chapter | dict") -> "Chapter":
        if isinstance(data, Chapter):
            return data
        payload = dict(data)
        # In worlds from before 2.0
        payload.pop("choice_reasoning", None)
        payload["summary"] = payload.pop("ai_summary", None) or payload.get("summary")
        return cls(**payload)

    @property
    def chosen(self) -> Optional[Choice]:
        """What the reader wants to happen after this chapter."""
        if self.own_choice:
            return Choice(id="own", text=self.own_choice)
        return next((choice for choice in self.choices if choice.id == self.selected_choice_id), None)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ChapterVersion:
    """A version of a chapter that is not in use."""

    chapter: Chapter
    after: dict  # WorldState.entities() at its end

    @classmethod
    def from_dict(cls, data: "ChapterVersion | dict") -> "ChapterVersion":
        if isinstance(data, ChapterVersion):
            return data
        return cls(chapter=Chapter.from_dict(data["chapter"]), after={**WorldState().entities(), **data["after"]})


@dataclass
class WorldConfig:
    title: str
    slug: str
    theme: str
    style_pack: str = "storybook-ink"
    # Model overrides. Empty follows Settings. An override applies only while the provider
    # it was chosen for is selected.
    text_model: str = ""
    text_provider: str = ""
    image_model: str = ""
    image_provider: str = ""
    maturity_level: str = "general"  # general, teen, mature, explicit
    preset: str = "cozy-adventure"  # Narrative preset defines the vibe/tone
    enable_choices: bool = False  # Interactive chapter choices

    # NAI-style memory system
    memory: Optional[str] = (
        None  # Always included in context (lore, background, key facts)
    )
    # Inserted at strategic point in prompt (style guidance, tone)
    authors_note: Optional[str] = None
    world_instructions: Optional[str] = (
        None  # Custom instructions specific to this world
    )

    @classmethod
    def from_dict(cls, data: "WorldConfig | dict") -> "WorldConfig":
        if isinstance(data, WorldConfig):
            return data
        return cls(**data)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class WorldState:
    next_chapter: int = 1
    characters: Dict[str, Character] = field(default_factory=dict)
    locations: Dict[str, Location] = field(default_factory=dict)
    items: Dict[str, Item] = field(default_factory=dict)
    chapters: List[Chapter] = field(default_factory=list)
    # Corrected by the reader, but not in the version of the latest chapter that is in use
    absent_characters: Dict[str, Character] = field(default_factory=dict)
    absent_locations: Dict[str, Location] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.characters = {key: Character.from_dict(value) for key, value in self.characters.items()}
        self.locations = {key: Location.from_dict(value) for key, value in self.locations.items()}
        self.items = {key: Item.from_dict(value) for key, value in self.items.items()}
        self.chapters = [Chapter.from_dict(chapter) for chapter in self.chapters]
        self.absent_characters = {key: Character.from_dict(value) for key, value in self.absent_characters.items()}
        self.absent_locations = {key: Location.from_dict(value) for key, value in self.absent_locations.items()}
        # A counter that is behind would write over a chapter that is already there.
        self.next_chapter = max([self.next_chapter, *(chapter.number + 1 for chapter in self.chapters)])

    @classmethod
    def from_dict(cls, data: "WorldState | dict") -> "WorldState":
        if isinstance(data, WorldState):
            return data
        if not isinstance(data, dict):
            raise TypeError("A world is an object")
        return cls(**{field.name: data[field.name] for field in fields(cls) if field.name in data})

    def entities(self) -> dict:
        """Everything but the chapters."""
        return {
            "characters": {
                key: character.to_dict() for key, character in self.characters.items()
            },
            "locations": {
                key: location.to_dict() for key, location in self.locations.items()
            },
            "items": {key: item.to_dict() for key, item in self.items.items()},
        }

    def to_dict(self) -> dict:
        return {
            **self.entities(),
            "next_chapter": self.next_chapter,
            "chapters": [chapter.to_dict() for chapter in self.chapters],
            "absent_characters": {key: character.to_dict() for key, character in self.absent_characters.items()},
            "absent_locations": {key: location.to_dict() for key, location in self.absent_locations.items()},
        }


@dataclass
class ChapterNotes:
    """What the app learns from reading a finished chapter."""

    summary: Optional[str] = None
    image_prompt: Optional[str] = None
    characters: List[Dict[str, str]] = field(default_factory=list)  # name, description, status
    locations: List[Dict[str, str]] = field(default_factory=list)  # name, description
    choices: List[Choice] = field(default_factory=list)


@dataclass
class GeneratedChapterDraft:
    markdown: str
    title: str
    text_model_used: Optional[str] = None
    warning: str = ""
