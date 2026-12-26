from __future__ import annotations

from dataclasses import asdict, dataclass, field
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
    visual_profile: Dict[str, str] = field(
        default_factory=dict
    )  # style tokens, palette hints
    status: Optional[str] = None  # Where they are and what is true for them now
    last_seen: Optional[int] = None  # Chapter number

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
    ai_summary: Optional[str] = None  # Only in chapters from before summary held it
    scene_prompt: Optional[str] = None
    image_prompt: Optional[str] = None  # Concise prompt optimized for image generation
    characters_in_scene: List[str] = field(default_factory=list)
    choices: List[Choice] = field(default_factory=list)
    selected_choice_id: Optional[str] = None
    choice_reasoning: Optional[str] = None
    generated_at: Optional[str] = None  # ISO format timestamp
    text_model_used: Optional[str] = None  # Model used for text generation
    image_model_used: Optional[str] = None  # Model used for image generation
    entity_context: Optional[dict] = None  # Entity state immediately before generation
    scene_filename: Optional[str] = None  # None: legacy lookup; empty: no published image

    def __post_init__(self) -> None:
        self.choices = [Choice.from_dict(choice) for choice in self.choices]

    @classmethod
    def from_dict(cls, data: "Chapter | dict") -> "Chapter":
        if isinstance(data, Chapter):
            return data
        payload = dict(data)
        payload["choices"] = [
            Choice.from_dict(choice) for choice in payload.get("choices", [])
        ]
        return cls(**payload)

    def to_dict(self) -> dict:
        return asdict(self)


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
    tick: int = 0
    next_chapter: int = 1
    characters: Dict[str, Character] = field(default_factory=dict)
    locations: Dict[str, Location] = field(default_factory=dict)
    items: Dict[str, Item] = field(default_factory=dict)
    chapters: List[Chapter] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.characters = {
            key: Character.from_dict(value) for key, value in self.characters.items()
        }
        self.locations = {
            key: Location.from_dict(value) for key, value in self.locations.items()
        }
        self.items = {key: Item.from_dict(value) for key, value in self.items.items()}
        self.chapters = [Chapter.from_dict(chapter) for chapter in self.chapters]

    @classmethod
    def from_dict(cls, data: "WorldState | dict") -> "WorldState":
        if isinstance(data, WorldState):
            return data
        payload = dict(data)
        return cls(
            tick=payload.get("tick", 0),
            next_chapter=payload.get("next_chapter", 1),
            characters={
                key: Character.from_dict(value)
                for key, value in payload.get("characters", {}).items()
            },
            locations={
                key: Location.from_dict(value)
                for key, value in payload.get("locations", {}).items()
            },
            items={
                key: Item.from_dict(value)
                for key, value in payload.get("items", {}).items()
            },
            chapters=[
                Chapter.from_dict(chapter) for chapter in payload.get("chapters", [])
            ],
        )

    def to_dict(self) -> dict:
        return {
            "tick": self.tick,
            "next_chapter": self.next_chapter,
            "characters": {
                key: character.to_dict() for key, character in self.characters.items()
            },
            "locations": {
                key: location.to_dict() for key, location in self.locations.items()
            },
            "items": {key: item.to_dict() for key, item in self.items.items()},
            "chapters": [chapter.to_dict() for chapter in self.chapters],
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
