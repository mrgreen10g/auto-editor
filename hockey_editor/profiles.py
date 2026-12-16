"""Presenter profiles keep speech, footage and channel assets consistent."""
import json,os
from pathlib import Path

PROFILES={'ru':[('ru_hockey','Хоккей · лонг'),('ru_cs','Counter-Strike · лонг'),('ru_combat','Бои · лонг'),('ru_combat_shorts','Бои · Shorts'),('ru_football','Футбол · лонг'),('ru_hockey_shorts','Хоккей · Shorts'),('ru_football_shorts','Футбол · Shorts'),('ru_hockey_top5_shorts','Хоккей · Shorts ТОП‑5'),('ru_football_top5_shorts','Футбол · Shorts ТОП‑5')],
          'uz':[('uz_football','Футбол · лонг'),('uz_hockey','Хоккей · лонг'),('uz_combat','Бои · лонг'),('uz_combat_shorts','Бои · Shorts'),('uz_football_shorts','Футбол · Shorts'),('uz_hockey_shorts','Хоккей · Shorts')]}


SPEAKER_GROUPS=[('uz_long','Сардор лонг'),('uz_shorts','Сардор шортс'),('said_long','Саид лонг'),('said_shorts','Саид шортс'),('ru_long','Егор лонг'),('ru_shorts','Егор шортс')]
# Internal profile IDs preserve compatibility with projects and asset kits.
for _language,_formats in PROFILES.items():
    _formats.sort(key=lambda item: (0 if 'football' in item[0] and 'top5' not in item[0] else 1 if 'combat' in item[0] else 2))
def presenter_for(profile,presenter=''):
    return ('said' if presenter=='said' else 'sardor') if profile.startswith('uz_') else 'egor'

def group_for(profile,presenter=''):
    return ('said' if presenter_for(profile,presenter)=='said' else 'uz' if profile.startswith('uz_') else 'ru')+('_shorts' if profile.endswith('_shorts') else '_long')
def group_profiles(group):
    return [(key,label) for key,label in PROFILES['uz' if group.startswith('said_') else group.split('_')[0]] if key.endswith('_shorts')==group.endswith('_shorts')]

def kit_path(profile='ru_hockey',presenter=''):
    if profile.startswith('uz_') and presenter_for(profile,presenter)=='said':
        return kit_path(profile).with_name('asset-kit-said-'+profile[3:].replace('_','-')+'.json')
    if profile in ('ru_hockey_top5_shorts','ru_football_top5_shorts'):profile='ru_hockey_shorts'
    if profile in ('ru_cs','ru_football_shorts','uz_combat_shorts','ru_combat','ru_combat_shorts'):return Path(os.environ.get('LOCALAPPDATA',str(Path.home()/'.cache')))/'HockeyAutoEditor'/('asset-kit-'+profile.replace('_','-')+'.json')
    if profile=='ru_football':return Path(os.environ.get('LOCALAPPDATA',str(Path.home()/'.cache')))/'HockeyAutoEditor'/'asset-kit-ru-football.json'
    if profile=='ru_hockey_shorts':return Path(os.environ.get('LOCALAPPDATA',str(Path.home()/'.cache')))/'HockeyAutoEditor'/'asset-kit-ru-shorts.json'
    if profile=='uz_hockey_shorts':return Path(os.environ.get('LOCALAPPDATA',str(Path.home()/'.cache')))/'HockeyAutoEditor'/'asset-kit-uz-hockey-shorts.json'
    if profile.endswith('_shorts'):return Path(os.environ.get('LOCALAPPDATA',str(Path.home()/'.cache')))/'HockeyAutoEditor'/'asset-kit-uz-shorts.json'
    return Path(os.environ.get('LOCALAPPDATA',str(Path.home()/'.cache')))/'HockeyAutoEditor'/('asset-kit-uz-hockey.json' if profile.startswith('uz_hockey') else 'asset-kit-uz-combat.json' if profile.startswith(('uz_combat','ru_combat')) else 'asset-kit-uz-football.json' if profile.startswith('uz_football') else 'asset-kit.json')


def load_materials(project):
    from .material_folder import load_kit
    project.asset_folder,project.assets=load_kit(kit_path(project.profile,project.presenter))


def has_edits(project):
    return bool(project.recording_times or project.episode_plan or any(
        b.events or b.card_overrides or b.edit_plan or b.asr_lines or b.source_hint or b.forecast
        or b.archive_pool or b.featured_pairs or b.top5_rank or b.match_ids
        for b in (project.intro,*project.blocks,project.outro)))


def _switch_state(project,previous):
    # Only fields reset below. These per-template drafts stay out of project v7.
    import copy
    blocks=[project.intro,*project.blocks,project.outro]
    inputs=(tuple(project.host_paths()),sorted(project.microphones.items()),
            [(b.uid,b.title,b.script) for b in blocks],[(m.id,m.path) for m in project.matches])
    fields='top5_rank sport forecast featured_pairs archive_pool language events event_search_key edit_plan edit_key card_overrides source_hint asr_lines speech_key speech_cards match_ids'
    def pick(obj,names):
        return {key:getattr(obj,key) for key in names.split()}
    drafts=project.__dict__.setdefault('_format_drafts',{})
    drafts[project.profile,previous]=copy.deepcopy((
        inputs,pick(project,'episode_plan episode_key recording_times full_video whole_episode'),
        pick(project.settings,'width height insert_frequency wobble subtitles'),
        [pick(b,fields) for b in blocks],[m.sport for m in project.matches]))
    def restore():
        saved=drafts.pop((project.profile,project.presenter),None)
        if saved is None or saved[0]!=inputs:return
        _,header,settings,rows,sports=saved
        vars(project).update(header)
        vars(project.settings).update(settings)
        for block,row in zip(blocks,rows):vars(block).update(row)
        for match,sport in zip(project.matches,sports):match.sport=sport
    return restore


def apply_profile(project,profile,presenter=None):
    if profile not in {p for values in PROFILES.values() for p,_ in values}:raise ValueError('Неизвестный шаблон.')
    previous=presenter_for(project.profile,project.presenter)
    project.presenter=presenter_for(profile,project.presenter if presenter is None else presenter)
    if project.profile==profile:
        if previous!=project.presenter:
            load_materials(project)
            from .preferences import restore_folder
            restore_folder(project)
            # Old media paths can otherwise remain in cached promo cards.
            project.episode_key=''
            for block in (project.intro,*project.blocks,project.outro):
                if block.edit_plan and any(c.get('asset') for c in block.edit_plan.get('cards',[])):
                    block.edit_key=''
        return
    restore=_switch_state(project,previous)
    previous_profile=project.profile
    was_short=project.profile.endswith('_shorts')
    # Shorts turn motion off. Do not copy that default into a long episode
    # or overwrite an explicit long-format choice on a round trip.
    if previous_profile=='uz_football':
        project._uz_long_wobble=project.settings.wobble
    if profile=='uz_football' and (was_short or hasattr(project,'_uz_long_wobble')):
        project.settings.wobble=getattr(project,'_uz_long_wobble',True)
    if profile.endswith('_shorts'):
        project.settings.width,project.settings.height=1080,1920
        if profile.startswith('uz_') and not (was_short and previous_profile.startswith('uz_')):
            project.settings.subtitles=True
        project.settings.wobble=False;project.settings.insert_frequency='high'
        project.full_video=True;project.whole_episode=True
    elif was_short:
        project.settings.width,project.settings.height=1920,1080
    project.profile=profile;project.episode_plan=None;project.episode_key='';project.recording_times=''
    language='uz' if profile.startswith('uz_') else 'ru'
    for block in [project.intro,*project.blocks,project.outro]:
        block.top5_rank=0
        block.sport='combat' if profile.startswith(('uz_combat','ru_combat')) else 'football' if 'football' in profile else 'cs' if profile=='ru_cs' else 'hockey';block.forecast='';block.featured_pairs=[]
        block.archive_pool=[]
        block.language=language;block.events=[];block.event_search_key='';block.edit_plan=None;block.edit_key='';block.card_overrides={};block.source_hint=[];block.asr_lines=[];block.speech_key='';block.speech_cards={}
    if profile=='ru_cs' or previous_profile=='ru_cs' or profile.startswith(('uz_combat','ru_combat')) or any(s.sport=='combat' for s in project.matches):
        for block in project.blocks:block.match_ids=[]
    else:
        for source in project.matches:source.sport='football' if 'football' in profile else 'cs' if profile=='ru_cs' else 'hockey'
    project.assets={}
    project.asset_folder=''
    try:
        load_materials(project)
    except (OSError,ValueError):pass
    restore()
