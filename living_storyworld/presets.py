from __future__ import annotations

from dataclasses import dataclass
from typing import Dict


@dataclass(frozen=True)
class Preset:
    key: str
    name: str
    description: str
    # What kind of things happen in this kind of story. The way it is written is the same for all of them.
    direction: str


PRESETS: Dict[str, Preset] = {
    "cozy-adventure": Preset(
        key="cozy-adventure",
        name="Cozy Adventure",
        description="Small dangers, good company and something to eat.",
        direction=(
            "This is a cozy adventure. The danger is small and close to home, people look after each other "
            "even while they bicker, and somebody usually has food. Curiosity gets people into trouble and "
            "kindness gets them out of it."
        ),
    ),
    "noir-mystery": Preset(
        key="noir-mystery",
        name="Noir Mystery",
        description="Someone is lying, someone needs money.",
        direction=(
            "This is a noir mystery. Someone is lying, someone needs money, and the main character is tired "
            "and good at the job. Clues are ordinary objects in the wrong place. Every answer is a real one, "
            "and it makes things worse."
        ),
    ),
    "epic-fantasy": Preset(
        key="epic-fantasy",
        name="Epic Fantasy",
        description="Kings, armies and old magic, seen from the ground.",
        direction=(
            "This is epic fantasy told from the ground. Kings, armies and old magic matter because of what "
            "they do to the people in the scene: who is marched off, whose farm is on the road. Magic has "
            "rules and a price, and people here are used to it. They speak plainly, without old-fashioned "
            "words."
        ),
    ),
    "solarpunk-explorer": Preset(
        key="solarpunk-explorer",
        name="Solarpunk Explorer",
        description="People who build, repair and argue about it.",
        direction=(
            "This is a hopeful story about people who fix things together. Their farms, boats and machines "
            "work in ways that can be explained and break in ways that can be repaired. The conflict is "
            "between people who each have a point."
        ),
    ),
    "gothic-horror": Preset(
        key="gothic-horror",
        name="Gothic Horror",
        description="An old house, a family and what one of them knows.",
        direction=(
            "This is gothic horror. Something is wrong with a house, a family or a marriage, and one of the "
            "people in it knows. Start from what is normal and let one thing after another be slightly off. "
            "Show the frightening thing clearly when it comes, and let people try to go on living with it."
        ),
    ),
    "space-opera": Preset(
        key="space-opera",
        name="Space Opera",
        description="Crews, debts and politics among the stars.",
        direction=(
            "This is space opera. Ships cost money, crews get on each other's nerves, and peoples with "
            "different manners share the same station. Big politics arrive as a small problem: a permit, a "
            "passenger, a debt. The technology is equipment that people use and complain about."
        ),
    ),
    "slice-of-life": Preset(
        key="slice-of-life",
        name="Slice of Life",
        description="Work, friends, family and what they don't say.",
        direction=(
            "This is a slice of ordinary life. What is at stake is a job, a friendship or a family dinner. "
            "Much of it is in what people avoid saying while they are busy with something else. It is often "
            "funny."
        ),
    ),
    "cosmic-horror": Preset(
        key="cosmic-horror",
        name="Cosmic Horror",
        description="Sensible people measure something that can't be true.",
        direction=(
            "This is cosmic horror. Sensible people with a job to do find something that can't be true, and "
            "check it with the tools they have. Say exactly what they measure and see. What they learn is "
            "worse than not knowing, and it changes what they do next."
        ),
    ),
    "cyberpunk-noir": Preset(
        key="cyberpunk-noir",
        name="Cyberpunk Noir",
        description="Rented lives, worn tech and a job that pays too well.",
        direction=(
            "This is cyberpunk. Everybody rents everything, parts of their own bodies included, and a company "
            "owns the rest. The technology is worn, patched and annoying. The main character takes a job for "
            "the money and finds out who really pays for it."
        ),
    ),
    "whimsical-fairy-tale": Preset(
        key="whimsical-fairy-tale",
        name="Whimsical Fairy Tale",
        description="Odd rules, talking animals and binding promises.",
        direction=(
            "This is a fairy tale with a straight face. Odd things happen by strict rules, animals and "
            "objects may have opinions, and nobody finds that strange. Promises are binding. It is funny and "
            "sometimes a little cruel, and a child would understand every word."
        ),
    ),
    "post-apocalyptic": Preset(
        key="post-apocalyptic",
        name="Post-Apocalyptic",
        description="Life goes on, years after everything fell apart.",
        direction=(
            "This takes place years after everything fell apart, and people are used to it. They trade, grow "
            "food, argue about water and remember different versions of what happened. Danger comes from "
            "weather, hunger and people with good reasons of their own."
        ),
    ),
    "historical-intrigue": Preset(
        key="historical-intrigue",
        name="Historical Intrigue",
        description="Letters, debts and marriages decide who has power.",
        direction=(
            "This is historical intrigue. Everyone has a position to lose, and power moves through letters, "
            "servants, debts and marriages. Food, clothes and work are right for the time and place, and they "
            "come up when somebody uses them. People speak plainly, without modern slang and without mock-old "
            "phrases."
        ),
    ),
}

DEFAULT_PRESET = PRESETS["cozy-adventure"]
