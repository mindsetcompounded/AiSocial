"""Script schema for story scenes (visual kind "story"), shared by both channels' script writers."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Setting = Literal["street", "office", "city", "home", "kitchen", "gym", "bedroom", "clinic", "bank", "park",
                  "trading_desk", "stage"]
Look = Literal["man_suit", "woman_suit", "man_casual", "woman_casual", "older_man", "older_woman",
               "doctor_man", "doctor_woman", "man_workout", "woman_workout"]
Action = Literal["idle", "talk", "point", "wave", "shrug", "cheer", "think", "sad", "worried", "surprised",
                 "walk_in", "typing", "count_money", "lift", "eat", "run", "sleepy"]
Prop = Literal["money_stack", "money_bag", "gold_bars", "coins", "piggy_bank", "chart_up", "chart_down",
               "phone", "laptop", "calendar", "briefcase", "house", "receipt", "trophy", "warning",
               "lightbulb", "clock", "heart", "apple", "salad", "dumbbell", "water", "scale", "bp_monitor",
               "coffee", "shoe", "clipboard", "moon"]


class Actor(BaseModel):
    look: Look = Field(description="Who: the same look in the same slot is the same person in every scene.")
    action: Action = Field(description="What they do, acting out the narration.")
    say: str = Field("", description="Speech bubble, max 6 words, or ''. Never a number the voice doesn't say.")


class StorySpec(BaseModel):
    setting: Setting
    cast: list[Actor] = Field(description="1 or 2 people.")
    props: list[Prop] = Field(default_factory=list, description="0-2 big props that pop in, matching the line.")
