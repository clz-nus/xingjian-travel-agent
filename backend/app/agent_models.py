"""Validated plan and task contracts shared by the Agent stages."""
from typing import Literal

from pydantic import BaseModel, Field

from .state import ProfilePatch, StopSetting


class StopUpdate(StopSetting):
    place_id: str


class MealRequest(BaseModel):
    comparison:bool=False
    day:int|None=Field(default=None,ge=1,le=14)
    kind: Literal['lunch','dinner']
    anchor_id: str = ''
    query: str = Field(default='餐厅',max_length=80)
    time: str = ''
    radius_m: int = Field(default=1500,ge=100,le=5000)
    anchor_policy:Literal['auto','explicit']='auto'
    city:str=''
    search_scope:Literal['auto','city','nearby']='auto'


class MealChoice(BaseModel):
    group_id:str=''
    day:int|None=Field(default=None,ge=1,le=14)
    kind: Literal['lunch','dinner']
    place_id: str


class SelectionChange(BaseModel):
    place_id:str
    selected:bool=True


class FreeNode(BaseModel):
    content:str=Field(default='',max_length=300)
    minutes:int=Field(default=30,ge=1,le=1440)
    day:int=Field(default=1,ge=1,le=14)
    position:Literal['start','after']='after'
    after_id:str=''


class DayReference(BaseModel):
    kind:Literal['trip_day','calendar_date','relative_to_arrival','relative_to_day','last_day','view_day']
    day:int|None=Field(default=None,ge=1,le=14)
    date:str=''
    offset:int=Field(default=0,ge=-14,le=14)
    anchor_id:str=''
    source_text:str=''


class DecisionStep(BaseModel):
    task_id:str=''
    depends_on:list[str]=Field(default_factory=list,max_length=20)
    target_days:list[int]=Field(default_factory=list,max_length=14)
    day_reference:DayReference|None=None
    planning_goal:str=''
    planning_start:str=''
    recommendation_only:bool=False
    choose_place:dict=Field(default_factory=dict)
    search_scope:str=''
    search_queries:list[str]=Field(default_factory=list,max_length=3)
    order_authorized:bool=False
    placements:list[dict]=Field(default_factory=list,max_length=16)
    change_evidence:dict[str,str]=Field(default_factory=dict)

    web_research:dict=Field(default_factory=dict)
    place_comparison:dict=Field(default_factory=dict)
    itinerary_revision:dict=Field(default_factory=dict)
    named_place:dict=Field(default_factory=dict)
    move_request:dict=Field(default_factory=dict)
    transport_request:dict=Field(default_factory=dict)
    arrival_advice:bool=False
    use_search_results:bool=False
    free_nodes:list[FreeNode]=Field(default_factory=list,max_length=8)
    journey_action:dict=Field(default_factory=dict)
    intent: Literal['search','plan','update','confirm','cancel','nearby','transport','chat','archive','export','reference'] = 'chat'
    query: str = Field(default='',max_length=100)
    city: str = Field(default='',max_length=40)
    reply: str = Field(default='',max_length=2500)
    selected_place_ids: list[str] | None = Field(default=None,max_length=64)
    profile_patch: ProfilePatch = Field(default_factory=ProfilePatch)
    stop_updates: list[StopUpdate] = Field(default_factory=list,max_length=16)
    meal_requests: list[MealRequest] = Field(default_factory=list,max_length=28)
    meal_choices: list[MealChoice] = Field(default_factory=list,max_length=28)
    brief_patch:dict=Field(default_factory=dict)
    active_day:int|None=Field(default=None,ge=1,le=14)
    load_action:Literal['','accept','move']=''
    load_day:int|None=Field(default=None,ge=1,le=14)
    archive_id:str=''
    export_format:Literal['markdown','json','text','pdf']='markdown'
    archive_title:str=Field(default='',max_length=100)
    refresh_weather:bool=False
    complete_day:bool=False
    selection_changes:list[SelectionChange]=Field(default_factory=list,max_length=40)
    focus_place_id:str=""


class Decision(DecisionStep):
    understanding:str=Field(default='',max_length=1500)
    goals:list[str]=Field(default_factory=list,max_length=20)
    clarification:str=Field(default='',max_length=1500)
    assumptions:list[str]=Field(default_factory=list,max_length=12)
    tasks:list[DecisionStep]=Field(default_factory=list,max_length=20)
