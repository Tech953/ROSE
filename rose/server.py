#!/usr/bin/env python3
"""ROSE server: shared room authority, persistence, timed ecological pulses."""
import argparse
from collections import OrderedDict
import copy
import json
import logging
import os
from pathlib import Path
import secrets
import shutil
import signal
import socket
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import urllib.error
import webbrowser
import world
import characters
import adventure
import companions
import engine
import geography
import scene
import tactical
import navigation
import visual_references
import lore_pack
import save_guard
from narrator import Narrator

ROOT=Path(__file__).resolve().parent
LOCK=threading.RLock()
DB=None
DB_PATH=None
LORE_PACK=None
RECOVERY=None
NARRATOR=Narrator()
ACTIVE={}
STATE_CACHE=OrderedDict()
STATE_CACHE_ROOMS=8
STATE_CACHE_BYTES=64*1024*1024
PULSE_SECONDS=30
BACKUP_SECONDS=30*60
STOP=threading.Event()

class RoseHTTPServer(ThreadingHTTPServer):
    """Use a larger listen queue so a browser reload can fetch assets in parallel."""
    request_queue_size=64

def init_db(path,require_table=False):
    global DB,LORE_PACK,DB_PATH,RECOVERY
    connection=None
    try:
        connection=sqlite3.connect(path,check_same_thread=False)
        save_guard.inspect_connection(connection,require_table=require_table)
        connection.execute(save_guard.CREATE_TABLE);connection.commit()
    except (sqlite3.DatabaseError,save_guard.SaveError) as exc:
        if connection is not None:
            try:connection.close()
            except sqlite3.Error:pass
        raise save_guard.SaveError(save_guard.startup_message(path,str(exc))) from exc
    DB=connection;DB_PATH=path;LORE_PACK=lore_pack.folder(path);RECOVERY=None;STATE_CACHE.clear()
def enter_recovery(path,message):
    """Keep the host available in recovery mode when the database cannot be opened."""
    global DB,DB_PATH,LORE_PACK,RECOVERY
    DB=None;DB_PATH=str(path);LORE_PACK=lore_pack.folder(str(path));RECOVERY=message;STATE_CACHE.clear()
def database_exists(path):
    return str(path)!=':memory:' and Path(path).exists()
def start_database(path):
    """Open the saved-worlds database and keep a dated copy of it for recovery."""
    init_db(path,require_table=database_exists(path))
    if str(path)==':memory:':return None
    return save_guard.copy_connection(DB,path)
def start_database_or_recover(path):
    """Start normally, or enter recovery mode with the clear startup reason."""
    existed=database_exists(path)
    try:init_db(path,require_table=existed)
    except save_guard.SaveError as exc:
        enter_recovery(path,str(exc))
        return None,str(exc)
    if str(path)==':memory:':return None,None
    try:return save_guard.copy_connection(DB,path),None
    except save_guard.SpaceError as exc:
        raise save_guard.SaveError(f'Rose could not write a checked startup save copy beside {path}: {exc}\nKeep the saved worlds file and lore pack and check free disk space and folder permissions, then start Rose again.') from exc
    except save_guard.SaveError as exc:
        try:DB.close()
        except sqlite3.Error:pass
        message=(f'Rose could not make a checked startup save copy from {path}: {exc}\n'
                 'The host started in recovery mode and the database and lore pack were not changed. Keep the files. '
                 f'Open the Rose launcher on this computer to restore a dated backup from {save_guard.backup_folder(path)} '
                 'or a save copy you downloaded.')
        enter_recovery(path,message)
        return None,message
def backup_now():
    """Make a dated copy of the saved worlds on demand."""
    world.require(RECOVERY is None and DB is not None and isinstance(DB_PATH,str),'The saved-worlds database is not open. Restore a saved copy first.')
    with LOCK:
        world.require(RECOVERY is None and DB is not None,'The saved-worlds database is not open. Restore a saved copy first.')
        return save_guard.copy_connection(DB,DB_PATH)
def timed_backup():
    """Keep a dated copy while the host runs; log a failure and keep the host running."""
    if RECOVERY is not None or DB is None or not isinstance(DB_PATH,str) or DB_PATH==':memory:':return None
    with LOCK:
        if RECOVERY is not None or DB is None:return None
        try:return save_guard.copy_connection(DB,DB_PATH)
        except Exception as exc:
            logging.warning('Timed save copy could not be made: %s',exc)
            return None
def clean_stop_copy():
    """Keep one dated copy on a clean stop; log a failure and let the host stop."""
    if RECOVERY is not None or DB is None or not isinstance(DB_PATH,str) or DB_PATH==':memory:':return None
    with LOCK:
        if DB is None:return None
        try:return save_guard.copy_connection(DB,DB_PATH)
        except Exception as exc:
            logging.warning('Clean-stop save copy could not be made: %s',exc)
            return None
def run_backups(stop=None,action=None):
    """Make timed copies at the set interval until the host stops."""
    stop=STOP if stop is None else stop
    action=timed_backup if action is None else action
    if BACKUP_SECONDS<=0:return
    while not stop.wait(BACKUP_SECONDS):
        action()
def stop_requested(signum,frame):
    raise KeyboardInterrupt
def require_live_lore_pack(checked):
    """Refuse a legacy restore when the live lore pack is damaged."""
    if not checked['legacy']:
        return
    try:
        save_guard.lore_pack_snapshot(DB_PATH)
    except save_guard.SaveError as exc:
        raise save_guard.SaveError('This legacy .sqlite3 copy restores the saved worlds only and cannot replace the damaged lore pack. Restore a .rose-save copy that includes the lore pack instead.') from exc

def _write_synced_file(path,data):
    with open(path,'wb') as handle:
        handle.write(data);handle.flush();os.fsync(handle.fileno())
class _OpenRestore:
    """Apply and undo a restore on the open database connection."""
    def make_safety(self):
        return save_guard.copy_safety_archive(DB,DB_PATH)
    def begin_apply(self,temp):
        pass
    def apply_database(self,temp):
        source=sqlite3.connect(str(temp))
        try:source.backup(DB)
        finally:source.close()
        return save_guard.inspect_connection(DB,require_table=True)
    def rollback_database(self,safety):
        raw=save_guard.archive_database_bytes(safety)
        rollback=save_guard.database_folder(DB_PATH)/('.rose-rollback-'+secrets.token_hex(6)+'.tmp')
        try:
            _write_synced_file(rollback,raw)
            connection=sqlite3.connect(str(rollback))
            try:connection.backup(DB)
            finally:connection.close()
        finally:
            try:rollback.unlink()
            except OSError:pass
    def commit(self):
        pass
    def release_failed_open(self,prior_recovery):
        pass
    def restore_sidecars(self):
        pass
    def rollback_log(self,lore):
        return 'Could not put back the prior lore pack after a failed restore.' if lore else 'Could not put back the prior saved-worlds database after a failed restore.'
    def rollback_message(self,safety,lore):
        if lore:
            return f'The save copy could not be restored and the prior lore pack could not be put back automatically. The safety copy {safety.name} in the backups folder holds the prior database and lore pack.'
        return f'The save copy could not be restored and the prior database could not be put back automatically. Restore {safety.name} from the backups folder before retrying.'
class _RecoveryRestore:
    """Apply and undo a restore on the damaged database file in recovery mode."""
    def __init__(self):
        self.saved_sidecars=[]
    def make_safety(self):
        if not Path(DB_PATH).exists():return None
        try:return save_guard.copy_file(DB_PATH,label=save_guard.BEFORE_RESTORE)
        except save_guard.SpaceError:raise
        except (OSError,save_guard.SaveError) as exc:raise RuntimeError('The damaged database could not be kept as a safety copy. The file was not changed; check free disk space and folder permissions.') from exc
    def begin_apply(self,temp):
        os.replace(temp,DB_PATH)
        live=Path(DB_PATH)
        for suffix in ('-journal','-wal','-shm'):
            sidecar=Path(DB_PATH+suffix)
            if sidecar.exists():
                kept=live.with_name('.rose-sidecar-'+secrets.token_hex(6)+suffix+'.tmp')
                os.replace(sidecar,kept)
                self.saved_sidecars.append((sidecar,kept))
    def apply_database(self,temp):
        init_db(DB_PATH)
        return DB.execute('SELECT COUNT(*) FROM worlds').fetchone()[0]
    def rollback_database(self,safety):
        if safety is None:
            Path(DB_PATH).unlink(missing_ok=True)
            return
        raw=save_guard.archive_database_bytes(safety)
        rollback=save_guard.database_folder(DB_PATH)/('.rose-rollback-'+secrets.token_hex(6)+'.tmp')
        try:
            _write_synced_file(rollback,raw)
            os.replace(rollback,DB_PATH)
        finally:
            try:rollback.unlink()
            except OSError:pass
    def commit(self):
        for _,kept in self.saved_sidecars:
            try:kept.unlink()
            except OSError:pass
        self.saved_sidecars=[]
    def release_failed_open(self,prior_recovery):
        global DB,RECOVERY
        if DB is not None:
            try:DB.close()
            except sqlite3.Error:pass
            DB=None;RECOVERY=prior_recovery
    def restore_sidecars(self):
        for sidecar,kept in self.saved_sidecars:
            try:os.replace(kept,sidecar)
            except OSError:logging.exception('Could not put back database sidecar %s',sidecar.name)
        self.saved_sidecars=[]
    def rollback_log(self,lore):
        return 'Could not put back the prior lore pack after a failed recovery restore.' if lore else 'Could not put back the damaged database after a failed recovery restore.'
    def rollback_message(self,safety,lore):
        target=safety.name if safety else DB_PATH
        part='the prior lore pack' if lore else 'the damaged file'
        return f'The save copy could not be restored and {part} could not be put back automatically. Restore {target} from the backups folder before retrying.'
class _SaveRestore:
    """One checked restore or recovery transaction with one rollback owner."""
    def __init__(self,raw,recovery):
        self.raw=raw
        self.mode=_RecoveryRestore() if recovery else _OpenRestore()
        self.prior_recovery=RECOVERY
        self.checked=None
        self.count=0
        self.temp=None
        self.safety=None
        self.stage=None
        self.old_lore=None
        self.lore_swapped=False
    def prepare(self):
        self.checked=save_guard.inspect_save_bytes(self.raw)
        require_live_lore_pack(self.checked)
        checked=self.checked
        lore_size=0 if checked['legacy'] else len(checked['lore_record'])+sum(len(value) for value in checked['lore_images'].values())
        save_guard.require_free_space(DB_PATH,extra=len(self.raw)+len(checked['database'])+lore_size)
        self.temp=save_guard.database_folder(DB_PATH)/('.rose-restore-'+secrets.token_hex(6)+'.tmp')
        _write_synced_file(self.temp,checked['database'])
        source=sqlite3.connect(str(self.temp))
        try:self.count=save_guard.inspect_connection(source,require_table=True)
        finally:source.close()
        if self.count!=checked['worlds']:raise save_guard.SaveError('The save copy world count did not match its checked database.')
    def stage_lore(self):
        if self.checked['legacy']:return None
        return save_guard.stage_lore_pack(DB_PATH,self.checked['lore_record'],self.checked['lore_images'])
    def apply(self):
        self.mode.begin_apply(self.temp)
        if self.stage is not None:
            self.old_lore=save_guard.swap_lore_pack(DB_PATH,self.stage)
            self.stage=None;self.lore_swapped=True
        restored=self.mode.apply_database(self.temp)
        if restored!=self.count:raise save_guard.SaveError('The restored world count did not match the save copy.')
    def run(self):
        try:
            self.prepare()
            self.safety=self.mode.make_safety()
            self.stage=self.stage_lore()
            try:self.apply()
            except BaseException:
                self.rollback()
                raise
            else:self.commit()
        finally:
            self.cleanup()
        return dict(restored=True,worlds=self.count,safety_copy=self.safety.name if self.safety else None,lore_entries=self.checked['lore_entries'])
    def rollback(self):
        rollback_error=None
        self.mode.release_failed_open(self.prior_recovery)
        try:
            self.mode.rollback_database(self.safety)
        except Exception:
            logging.exception(self.mode.rollback_log(lore=False))
            rollback_error=RuntimeError(self.mode.rollback_message(self.safety,lore=False))
        if self.lore_swapped:
            try:
                save_guard.restore_lore_pack(DB_PATH,self.old_lore)
                self.old_lore=None
            except Exception:
                logging.exception(self.mode.rollback_log(lore=True))
                if rollback_error is None:rollback_error=RuntimeError(self.mode.rollback_message(self.safety,lore=True))
        self.mode.restore_sidecars()
        if rollback_error is not None:raise rollback_error
    def commit(self):
        self.mode.commit()
        if self.old_lore is not None:
            save_guard.commit_lore_pack(self.old_lore);self.old_lore=None
    def cleanup(self):
        if self.temp is not None:
            try:self.temp.unlink()
            except OSError:pass
        if self.stage is not None:
            save_guard.discard_lore_pack(self.stage);self.stage=None
        if self.old_lore is not None and not self.lore_swapped:
            save_guard.discard_lore_pack(self.old_lore);self.old_lore=None
def restore_database(raw):
    """Validate a save copy and replace every saved world and the lore pack, keeping the prior state."""
    world.require(isinstance(DB_PATH,str) and DB is not None,'The saved-worlds database is not open.')
    result=_SaveRestore(raw,recovery=False).run()
    ACTIVE.clear();STATE_CACHE.clear()
    return result
def recover_database(raw):
    """Replace a damaged database and lore pack from a checked save copy and open it without a restart."""
    global RECOVERY
    world.require(RECOVERY is not None and isinstance(DB_PATH,str),'Rose is not in recovery mode.')
    result=_SaveRestore(raw,recovery=True).run()
    RECOVERY=None
    ACTIVE.clear();STATE_CACHE.clear()
    return result
def save(w):
    encoded=json.dumps(w)
    with DB:
        DB.execute('INSERT OR REPLACE INTO worlds VALUES (?,?)',(w['code'],encoded))
    STATE_CACHE.pop(w['code'],None)
def fetch_row(code):
    row=DB.execute('SELECT state FROM worlds WHERE code=?',(code,)).fetchone()
    world.require(row is not None,'World not found. Check the room code and host address.')
    return row[0]
def decode_world(text):
    w=json.loads(text);world.require(w.get('game')=='Rose' and w.get('engine_schema')==1,'This is not a Rose engine save. Use a separate Rose database.');adventure.init(w)
    for c in w['cells'].values():c.setdefault('fauna',3)
    companions.ensure_world(w)
    tactical.settle(w)
    return w
def fetch(code):
    return decode_world(fetch_row(code))
def identify(w,token):
    world.require(isinstance(token,str),'Invalid session.')
    p=next((p for p in w['players'] if secrets.compare_digest(p['token'],token)),None)
    world.require(p is not None,'Session not recognized. Join this world or restore this browser’s session.')
    return p
def get_state(w,p):
    s=world.snapshot(w,p);s['narrator_enabled']=bool(NARRATOR.url);s['pulse_seconds']=PULSE_SECONDS
    s['clock_error']=ACTIVE.get(w['code'],{}).get('clock_error','')
    return s
def state_room(code):
    """Keep the decoded saved world and seat replies for read-only state polls."""
    entry=STATE_CACHE.get(code)
    if entry is not None:
        STATE_CACHE.move_to_end(code);return entry
    raw=fetch_row(code);w=decode_world(raw)
    entry=dict(world=w,bytes=len(raw),states={});STATE_CACHE[code]=entry
    total=sum(item['bytes'] for item in STATE_CACHE.values())
    while STATE_CACHE and (len(STATE_CACHE)>STATE_CACHE_ROOMS or total>STATE_CACHE_BYTES):
        _,removed=STATE_CACHE.popitem(last=False);total-=removed['bytes']
    return entry
def state_view(w,p):
    view=dict(w);view['cells']=dict(w['cells']);key=world.key(*p['pos'])
    if key in view['cells']:view['cells'][key]=copy.deepcopy(view['cells'][key])
    view['players']=copy.deepcopy(w.get('players',[]));view['actors']=copy.deepcopy(w.get('actors',[]))
    view['journal']=list(w.get('journal',[]));view['reputation']=dict(w.get('reputation',{}))
    for field in ('residents','businesses','substrate'):
        if field in w:view[field]=copy.deepcopy(w[field])
    return view
def cached_state(code,entry,p):
    """Return cached UTF-8 reply bytes for a seat, encoding once on a miss."""
    key=(p['id'],bool(NARRATOR.url),PULSE_SECONDS,ACTIVE.get(code,{}).get('clock_error',''))
    reply=entry['states'].get(key)
    if reply is None:
        view=state_view(entry['world'],p);player=next(a for a in view['players'] if a['id']==p['id'])
        reply=json.dumps(get_state(view,player)).encode();entry['states'][key]=reply
    return reply
def state_poll(d,encoded=False):
    """Return a state snapshot as cached reply bytes or as a fresh dictionary."""
    code=str(d.get('code','')).upper().strip()
    entry=state_room(code);w=entry['world'];p=identify(w,d.get('token'))
    ACTIVE.setdefault(code,dict(seen=time.monotonic(),next=time.monotonic()+PULSE_SECONDS))['seen']=time.monotonic()
    ACTIVE[code]['traveling']=any(a.get('overworld',{}).get('status')=='traveling' for a in w['players'])
    reply=cached_state(code,entry,p)
    return reply if encoded else json.loads(reply)

def request(d):
    op=d.get('op');code=str(d.get('code','')).upper().strip()
    if op=='create':
        world.require(DB.execute('SELECT COUNT(*) FROM worlds').fetchone()[0]<100,'Host limit reached: 100 saved worlds.')
        seed=d.get('seed','');world.require(isinstance(seed,str) and len(seed)<=80,'Use a seed of up to 80 characters.')
        plan=d.get('project')
        if plan is not None:
            world.require(not seed and d.get('rules') is None and d.get('profile') is None,'Send a project template or its seed, profile and rules, not both.')
            plan=engine.validate_project(plan);seed=plan['seed'];rules=plan['rules'];profile=plan['profile']
            character=d.get('character') if d.get('character') is not None else plan.get('character')
        else:rules=d.get('rules');profile=d.get('profile','balanced');character=d.get('character')
        w=world.new_world(seed or None,d.get('layout','atlas'),rules,profile);p=world.add_player(w,d.get('name'),d.get('build'),character)
        while True:
            code=''.join(secrets.choice(ROOM_CODE) for _ in range(8))
            if not DB.execute('SELECT 1 FROM worlds WHERE code=?',(code,)).fetchone():break
        w['code']=code;save(w);ACTIVE[code]=dict(seen=time.monotonic(),next=time.monotonic()+PULSE_SECONDS)
        return dict(code=code,id=p['id'],token=p['token'])
    if op=='state':return state_poll(d)
    w=fetch(code)
    if op=='join':
        p=world.add_player(w,d.get('name'),d.get('build'),d.get('character'));w['revision']+=1;world.emit(w,p['name']+' joins the field station.','story');save(w)
        ACTIVE.setdefault(code,dict(seen=time.monotonic(),next=time.monotonic()+PULSE_SECONDS))['seen']=time.monotonic()
        ACTIVE[code]['traveling']=any(a.get('overworld',{}).get('status')=='traveling' for a in w['players'])
        return dict(code=code,id=p['id'],token=p['token'])
    p=identify(w,d.get('token'))
    ACTIVE.setdefault(code,dict(seen=time.monotonic(),next=time.monotonic()+PULSE_SECONDS))['seen']=time.monotonic()
    ACTIVE[code]['traveling']=any(a.get('overworld',{}).get('status')=='traveling' for a in w['players'])
    if op=='engine_export':
        return engine.blueprint(w)
    if op=='particle_export':
        target=d.get('target','');world.require(isinstance(target,str) and len(target)<=30,'Choose a bounded particle identity.')
        return world.particles.export(w,p,world,target)
    if op=='vrex_export':
        world.require(not p['percept']['address'],'Return to the baseline field to export its VREX record.')
        f=world.particles.field(w,p,world);v=f.get('vrex')
        world.require(v is not None,'Configure VREX before exporting its measurements.')
        import copy
        return dict(format='Rose-VREX-systems',schema=1,engine_version=world.VERSION,source=world.particles.research.PROTOCOL['source'],field=f['address'],tick=w['tick'],state=copy.deepcopy(v),energy=world.particles.vrex.audit(v))
    if op=='research_export':
        world.particles.ensure(w,p)
        world.require(not p['percept']['address'],'Return to a baseline workshop to export its systems measurement.')
        return world.particles.research.export(world.particles.field(w,p,world))
    if op in {'physics_export','physics_diagnose'}:
        world.require(not p.get('percept',{}).get('address'),'Return to the baseline field for its mechanical development record.')
        f=w.get('substrate',{}).get('fields',{}).get('base:'+world.key(*p['pos']))
        world.require(f is not None,'This field has no retained mechanism.')
        if op=='physics_diagnose':
            world.require(f.get('vrex') is not None,'Fit a mechanism or configure the source model before development tests.')
            return world.machines.diagnostics(f['vrex'])
        return world.machines.export(w,f,world.VERSION)
    if op=='export':
        return dict(title='Rose field journal',seed=w['seed'],tick=w['tick'],character={k:v for k,v in p.items() if k!='token'},journal=w['journal'],reputation=w['reputation'])
    if op=='narrate':return ('narrate',get_state(w,p))
    if op=='interpret':
        text=d.get('text');world.require(isinstance(text,str) and 0<len(text)<=1200,'Use 1–1,200 characters.');return ('interpret',dict(text=text,state=get_state(w,p)))
    world.require(type(d.get('revision'))==int and d['revision']==w['revision'],'The world changed. Review the new state and submit your action again; nothing was spent.')
    if op in ['start','pause']:
        world.require(p['id']==w['host'],'Only the host can change the world clock.')
        if op=='start':world.require(not w['started'],'Already started.');w['started']=True
        else:w['paused']=not w['paused']
        w['revision']+=1;ACTIVE[code]['next']=time.monotonic()+PULSE_SECONDS
        ACTIVE[code].pop('clock_error',None)
        result=None
    elif op=='particle_import':
        world.particles.ensure(w,p)
        result=world.particles.import_objects(w,p,d.get('data'),world);w['revision']+=1
    elif op=='character':
        world.require(not w['started'],'Character editing locks when the expedition begins.')
        p['character']=characters.validate_starting(d.get('character'),d.get('build',p['build']));p['build']=p['character']['role'];w['revision']+=1;result=None
    elif op=='act':
        raw=d.get('text','');world.require(isinstance(raw,str) and len(raw)<=1200,'Action text is too long.')
        intent=d.get('intent')
        if intent is not None:
            world.require(isinstance(intent,dict) and set(intent)=={'action','target'} and isinstance(intent['action'],str) and isinstance(intent['target'],str),'Invalid proposed action.')
            target_limit=80 if intent['action'] in {'particle_tune','particle_excite','particle_quench','particle_survey','particle_audit','vrex_configure','vrex_stimulus','vrex_pump','vrex_stop','vrex_perturb','vrex_expand','vrex_diagnose','machine_fit','machine_operate','machine_stop'} else 30
            world.require(len(intent['target'])<=target_limit,'Invalid proposed action.')
        else:
            intent,error=world.parse(raw)
            if error:return dict(state=get_state(w,p),result=dict(text=error,mechanics='',intent=None,time_spent=False))
        result=world.act(w,p,intent,raw)
    elif op=='chat':
        msg=d.get('text');world.require(isinstance(msg,str) and 0<len(msg.strip())<=500,'Chat uses 1–500 characters.');world.emit(w,p['name']+': '+msg.strip(),'chat');w['revision']+=1;result=None
    elif op=='leave':
        world.require(len(w['players'])>1,'The last player can disconnect; their saved world remains.')
        world.require(not tactical.any_active(w),'Finish active encounters before releasing a seat. Disconnect keeps the seat; the host can advance a waiting turn.')
        companions.release_all(w,p);w['players']=[a for a in w['players'] if a['id']!=p['id']]
        if w['host']==p['id']:w['host']=w['players'][0]['id']
        w['revision']+=1;save(w);return dict(left=True)
    else:raise ValueError('Unknown operation.')
    state=get_state(w,p)
    ACTIVE[code]['traveling']=any(a.get('overworld',{}).get('status')=='traveling' for a in w['players'])
    save(w);return dict(state=state,result=result)

def pulse(now=None):
    now=time.monotonic() if now is None else now
    with LOCK:
        for code,activity in list(ACTIVE.items()):
            if now-activity['seen']>300:ACTIVE.pop(code,None);continue
            if activity.get('clock_error'):continue
            try:
                if activity.get('traveling') and now>=activity.get('travel_next',now):
                    activity['travel_next']=now+1
                    moved=False
                    w=fetch(code)
                    for p in w['players']:
                        moved=navigation.advance(w,p,world) or moved
                    activity['traveling']=any(p.get('overworld',{}).get('status')=='traveling' for p in w['players'])
                    if moved:save(w)
                if now<activity['next']:continue
                activity['next']=now+PULSE_SECONDS
                w=fetch(code)
                if w['started'] and not w['paused'] and not tactical.any_active(w):world.tick(w);save(w)
            except Exception:
                # One room must not kill the shared clock worker or commit partial work.
                activity['clock_error']='Automatic updates stopped for this world. Your latest saved state is retained. The host can pause/resume the clock to retry.'
                logging.exception('Automatic update failed for Rose room %s',code)
def run_clock():
    while not STOP.wait(1):pulse()

ROOM_CODE='ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
_HOST_ADDRESSES=None

def host_addresses():
    """Addresses a phone on the same network can use to reach this host."""
    global _HOST_ADDRESSES
    if _HOST_ADDRESSES is not None:return _HOST_ADDRESSES
    found=[]
    probe=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
    try:
        probe.connect(('203.0.113.1',9));found.append(probe.getsockname()[0])
    except OSError:
        pass
    finally:
        probe.close()
    try:
        for info in socket.getaddrinfo(socket.gethostname(),None,socket.AF_INET):
            if info[4][0] not in found:found.append(info[4][0])
    except OSError:
        pass
    _HOST_ADDRESSES=[ip for ip in found if not ip.startswith('127.')][:3]
    return _HOST_ADDRESSES

class Handler(BaseHTTPRequestHandler):
    def reply(self,status,data,ctype='application/json; charset=utf-8',headers=None):
        body=data if isinstance(data,bytes) else json.dumps(data).encode()
        self.send_response(status);self.send_header('Content-Type',ctype);self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        for name,value in (headers or {}).items():self.send_header(name,value)
        self.end_headers();self.wfile.write(body)
    def do_GET(self):
        if self.path.startswith('/art/'):
            path=(ROOT/'static'/self.path.lstrip('/')).resolve();art_root=(ROOT/'static'/'art').resolve()
            if not path.is_relative_to(art_root) or path.suffix.lower() not in {'.png','.webp'} or not path.is_file():return self.reply(404,dict(error='Art asset not found.'))
            return self.reply(200,path.read_bytes(),'image/png' if path.suffix.lower()=='.png' else 'image/webp')
        files={'/':('index.html','text/html; charset=utf-8'),'/app.js':('app.js','text/javascript; charset=utf-8'),'/scene.js':('scene.js','text/javascript; charset=utf-8'),'/prefabs.js':('prefabs.js','text/javascript; charset=utf-8'),'/art-manifest.json':('art-manifest.json','application/json'),'/style.css':('style.css','text/css; charset=utf-8'),'/creator.js':('creator.js','text/javascript; charset=utf-8'),'/atlas.svg':('atlas.svg','image/svg+xml'),'/world-reference.jpg':('../reference/maps/world-reference-1.jpg','image/jpeg'),'/needle-reference.jpg':('../reference/maps/world-reference-2.jpg','image/jpeg')}
        files['/overworld.js']=('overworld.js','text/javascript; charset=utf-8')
        files['/ui.js']=('ui.js','text/javascript; charset=utf-8')
        files['/art-manifest-vector.json']=('art-manifest-vector.json','application/json')
        files['/art-manifest-rendered.json']=('art-manifest-rendered.json','application/json')
        files['/art-manifest-rendered-legacy.json']=('art-manifest-rendered-legacy.json','application/json')
        files['/display.js']=('display.js','text/javascript; charset=utf-8')
        files['/audio.js']=('audio.js','text/javascript; charset=utf-8')
        files['/lighting.js']=('lighting.js','text/javascript; charset=utf-8')
        files['/environment.js']=('environment.js','text/javascript; charset=utf-8')
        files['/weather.js']=('weather.js','text/javascript; charset=utf-8')
        files['/material-visuals.js']=('material-visuals.js','text/javascript; charset=utf-8')
        files['/animations.js']=('animations.js','text/javascript; charset=utf-8')
        files['/motion-visuals.js']=('motion-visuals.js','text/javascript; charset=utf-8')
        files['/terrain.js']=('terrain.js','text/javascript; charset=utf-8')
        files['/particulate.js']=('particulate.js','text/javascript; charset=utf-8')
        files['/lighting-signatures.json']=('lighting-signatures.json','application/json')
        files['/survey-format.js']=('survey-format.js','text/javascript; charset=utf-8')
        files['/survey.js']=('survey.js','text/javascript; charset=utf-8')
        files['/survey-trace.html']=('survey-trace.html','text/html; charset=utf-8')
        files['/survey-trace.js']=('survey-trace.js','text/javascript; charset=utf-8')
        files['/projects.js']=('projects.js','text/javascript; charset=utf-8')
        files['/lore-pack.html']=('lore-pack.html','text/html; charset=utf-8')
        files['/lore-pack.js']=('lore-pack.js','text/javascript; charset=utf-8')
        files['/join-qr.js']=('join-qr.js','text/javascript; charset=utf-8')
        files['/project-templates-guide.txt']=('../docs/PROJECT-CREATION-TEMPLATES.md','text/plain; charset=utf-8')
        files['/save-protection-guide.txt']=('../docs/SAVE-PROTECTION.md','text/plain; charset=utf-8')
        files['/continental-survey.json']=('continental-survey.json','application/json')
        files['/continental-reference.jpg']=('../reference/maps/continental-reference.jpg','image/jpeg')
        files['/resonance-reference.jpg']=('../reference/science/resonance-light-projection.jpg','image/jpeg')
        files['/vrex-reference.pdf']=('../reference/science/vrex-v3-systems-reference.pdf','application/pdf')
        files['/vrex-proposal.pdf']=files['/vrex-reference.pdf']
        files['/lore-transport.html']=('lore-transport.html','text/html; charset=utf-8')
        files['/lore-transport-catalog.json']=('../reference/lore-transport/catalog.json','application/json')
        files['/lore-transport-guide.txt']=('../docs/LORE-TRANSPORT-INTEGRATION.md','text/plain; charset=utf-8')
        files['/weather-response-guide.txt']=('../docs/WEATHER-RESPONSE-GUIDE.md','text/plain; charset=utf-8')
        files['/visual-references.html']=('visual-references.html','text/html; charset=utf-8')
        files['/visual-references.js']=('visual-references.js','text/javascript; charset=utf-8')
        files['/visual-references.css']=('visual-references.css','text/css; charset=utf-8')
        files['/visual-reference-catalog.json']=('../reference/visual-corpus/catalog.json','application/json')
        files['/visual-reference-review.txt']=('../docs/VISUAL-REFERENCE-REVIEW.md','text/plain; charset=utf-8')
        files.update(visual_references.ASSET_ROUTES)
        files['/art-direction.js']=('art-direction.js','text/javascript; charset=utf-8')
        files['/art-direction-runtime.json']=('art-direction-runtime.json','application/json')
        files['/art-direction-register.json']=('../reference/art-direction/direction-v018.json','application/json')
        files['/art-direction.html']=('art-direction.html','text/html; charset=utf-8')
        files['/art-direction-guide.txt']=('../docs/ART-DIRECTION-AND-TEXT-INTERPRETATION.md','text/plain; charset=utf-8')
        files['/art-direction-preview.png']=('../docs/Rose-art-direction-comparison-v018.png','image/png')
        for index,name in enumerate(['CORP-E PRODUCTS.png','CORP-E PRODUCTS pt. 2.png','CODE.png','CODE FINAL.png']):
            files[f'/lore-transport-image-{index}.png']=('../reference/lore-transport/PROTOTYPE IMAGE v2/'+name,'image/png')
        if self.path=='/health':return self.reply(200,dict(ok=True,game='Rose',version=world.VERSION,addresses=host_addresses(),recovery=RECOVERY is not None))
        if self.path=='/save-status':
            if not lore_pack.is_loopback(self.client_address[0]):return self.reply(403,dict(error=save_guard.SAME_COMPUTER))
            with LOCK:backups=save_guard.list_backups(DB_PATH) if isinstance(DB_PATH,str) else []
            last_copy=save_guard.backup_time_text(backups[0]['name']) if backups else ''
            return self.reply(200,dict(recovery=RECOVERY is not None,error=RECOVERY or '',backups=backups,last_copy=last_copy,backup_minutes=BACKUP_SECONDS//60,max_backups=save_guard.MAX_BACKUPS))
        if self.path=='/save-copy':
            if not lore_pack.is_loopback(self.client_address[0]):return self.reply(403,dict(error=save_guard.SAME_COMPUTER))
            if RECOVERY is not None:return self.reply(503,dict(error=save_guard.RECOVERY_NOTICE))
            try:
                with LOCK:data=save_guard.snapshot_bytes(DB,DB_PATH)
                return self.reply(200,data,save_guard.SAVE_TYPE,{'Content-Disposition':f'attachment; filename="{save_guard.download_name()}"'})
            except save_guard.SpaceError as exc:return self.reply(507,dict(error=str(exc)))
            except save_guard.SaveError as exc:return self.reply(500,dict(error='Rose found a problem in its saved-worlds database or lore pack: '+str(exc)))
            except Exception:
                logging.exception('Save copy download failed')
                return self.reply(500,dict(error='The save copy could not be prepared. Your saved worlds are unchanged.'))
        if self.path=='/lore-pack.json':
            if LORE_PACK is None:return self.reply(500,dict(error='The lore pack is not initialized.'))
            try:return self.reply(200,lore_pack.read(LORE_PACK))
            except (OSError,ValueError):return self.reply(500,dict(error='The saved lore pack cannot be read.'))
        if self.path.startswith('/lore-pack/images/'):
            name=self.path.split('?',1)[0][len('/lore-pack/images/'):]
            path=lore_pack.image_path(LORE_PACK,name) if LORE_PACK is not None else None
            if path is None:return self.reply(404,dict(error='Image not found.'))
            return self.reply(200,path.read_bytes(),'image/jpeg')
        if self.path.startswith('/j/'):
            code=self.path[3:].split('?',1)[0].strip('/').upper()
            if len(code)!=8 or any(char not in ROOM_CODE for char in code):return self.reply(404,dict(error='Not found'))
            return self.reply(200,(ROOT/'static'/'index.html').read_bytes(),'text/html; charset=utf-8')
        if self.path=='/catalog':return self.reply(200,dict(builds=characters.ROLES,characters=characters.catalog(),help=world.HELP,engine=engine.catalog()))
        if self.path=='/survey-approaches.json':return self.reply(200,[dict(id=key,name=landmark['name']) for key,landmark in geography.LANDMARKS.items()])
        if self.path not in files:return self.reply(404,dict(error='Not found'))
        name,mime=files[self.path];self.reply(200,(ROOT/'static'/name).read_bytes(),mime)
    def request_length(self):
        try:return int(self.headers.get('Content-Length','0'))
        except (TypeError,ValueError):return 0
    def drain_body(self,n):
        # Answer first, then read a small unread body so Windows does not reset the reply.
        self.connection.settimeout(0.5)
        try:
            while n>0:
                chunk=self.rfile.read(min(n,8192))
                if not chunk:break
                n-=len(chunk)
        except OSError:pass
    def lore_pack_write_allowed(self):
        # The write rule is the client address, not the URL a page used.
        if not lore_pack.is_loopback(self.client_address[0]):
            self.reply(403,dict(error=lore_pack.SAME_COMPUTER))
            n=self.request_length()
            if 0<n<=65536:self.drain_body(n)
            return False
        if LORE_PACK is None:
            self.reply(500,dict(error='The lore pack is not initialized.'))
            return False
        origin=self.headers.get('Origin')
        if origin:
            from urllib.parse import urlparse
            if urlparse(origin).netloc!=self.headers.get('Host'):
                self.reply(400,dict(error='Cross-origin actions are not accepted.'))
                n=self.request_length()
                if 0<n<=65536:self.drain_body(n)
                return False
        return True
    def lore_pack_body(self):
        world.require(self.headers.get('Content-Type','').split(';')[0]=='application/json','JSON required.')
        n=self.request_length();world.require(0<n<=lore_pack.BODY_MAX,'Request must be at most 6 MiB.')
        self.connection.settimeout(10)
        d=json.loads(self.rfile.read(n));world.require(isinstance(d,dict),'JSON object required.')
        return d
    def lore_pack_post(self):
        try:
            if not self.lore_pack_write_allowed():return
            d=self.lore_pack_body()
            with LOCK:entry=lore_pack.write_entry(LORE_PACK,d)
            self.reply(201,dict(entry=entry))
        except (ValueError,TypeError,KeyError) as exc:self.reply(400,dict(error=str(exc)))
        except Exception:
            self.reply(500,dict(error='The lore pack could not be saved. The prior pack is retained.'))
    def lore_pack_change(self,action):
        path=self.path.split('?',1)[0]
        prefix='/lore-pack/'
        if not path.startswith(prefix):return self.reply(404,dict(error='Not found'))
        ident=path[len(prefix):]
        try:
            if not self.lore_pack_write_allowed():return
            if action=='update':
                d=self.lore_pack_body()
                with LOCK:entry=lore_pack.update_entry(LORE_PACK,ident,d)
            else:
                with LOCK:entry=lore_pack.delete_entry(LORE_PACK,ident)
            self.reply(200,dict(entry=entry))
        except lore_pack.MissingEntry as exc:self.reply(404,dict(error=str(exc)))
        except (ValueError,TypeError,KeyError) as exc:self.reply(400,dict(error=str(exc)))
        except Exception:
            self.reply(500,dict(error='The lore pack could not be changed. The prior pack is retained.'))
    def save_write_allowed(self):
        # Restoring replaces every saved world, so only a local host request may ask.
        if not lore_pack.is_loopback(self.client_address[0]):
            self.reply(403,dict(error=save_guard.SAME_COMPUTER))
            n=self.request_length()
            if 0<n<=65536:self.drain_body(n)
            return False
        origin=self.headers.get('Origin')
        if origin:
            from urllib.parse import urlparse
            if urlparse(origin).netloc!=self.headers.get('Host'):
                self.reply(400,dict(error='Cross-origin actions are not accepted.'))
                n=self.request_length()
                if 0<n<=65536:self.drain_body(n)
                return False
        return True
    def save_restore_body(self):
        n=self.request_length()
        if self.headers.get('Content-Type','').split(';')[0].strip().lower() not in (save_guard.SAVE_TYPE,save_guard.LEGACY_TYPE):
            if 0<n<=65536:self.drain_body(n)
            raise ValueError('Choose a save copy file to restore.')
        if not 0<n<=save_guard.MAX_UPLOAD:
            if 0<n<=65536:self.drain_body(n)
            raise ValueError('Choose a save copy of at most 128 MiB.')
        self.connection.settimeout(30)
        data=self.rfile.read(n)
        if len(data)!=n:raise ValueError('The whole save copy was not received. Try again.')
        return data
    def save_restore(self):
        try:
            if not self.save_write_allowed():return
            data=self.save_restore_body()
            with LOCK:result=recover_database(data) if RECOVERY is not None else restore_database(data)
            self.reply(200,result)
        except save_guard.SpaceError as exc:self.reply(507,dict(error='The save copy cannot be restored: '+str(exc)))
        except save_guard.SaveError as exc:self.reply(400,dict(error='This save copy cannot be restored: '+str(exc)))
        except (ValueError,TypeError,KeyError) as exc:self.reply(400,dict(error=str(exc)))
        except RuntimeError as exc:self.reply(500,dict(error=str(exc)))
        except Exception:
            logging.exception('Save restore failed')
            self.reply(500,dict(error='The save copy could not be restored. Your prior saved worlds are retained.'))
    def save_backup_now(self):
        try:
            if not self.save_write_allowed():return
            n=self.request_length()
            if self.headers.get('Content-Type','').split(';')[0].strip().lower()!='application/json':
                if 0<n<=65536:self.drain_body(n)
                raise ValueError('Press BACK UP NOW to make a dated save copy.')
            if not 0<n<=4096:
                if 0<n<=65536:self.drain_body(n)
                raise ValueError('Press BACK UP NOW to make a dated save copy.')
            self.connection.settimeout(10)
            try:d=json.loads(self.rfile.read(n))
            except (ValueError,UnicodeDecodeError):raise ValueError('Press BACK UP NOW to make a dated save copy.')
            if not isinstance(d,dict):raise ValueError('Press BACK UP NOW to make a dated save copy.')
            if RECOVERY is not None:
                self.reply(503,dict(error=save_guard.RECOVERY_NOTICE))
                return
            path=backup_now()
            checked=save_guard.inspect_save_file(path)
            self.reply(200,dict(backed_up=True,name=path.name,worlds=checked['worlds'],lore_entries=checked['lore_entries'],last_copy=save_guard.backup_time_text(path.name)))
        except save_guard.SpaceError as exc:self.reply(507,dict(error=str(exc)))
        except save_guard.SaveError as exc:self.reply(500,dict(error='Rose could not make a save copy: '+str(exc)))
        except (ValueError,TypeError,KeyError) as exc:self.reply(400,dict(error=str(exc)))
        except Exception:
            logging.exception('Manual save copy failed')
            self.reply(500,dict(error='The save copy could not be made. Your saved worlds are unchanged.'))
    def save_backup_restore(self):
        try:
            if not self.save_write_allowed():return
            n=self.request_length()
            if self.headers.get('Content-Type','').split(';')[0].strip().lower()!='application/json':
                if 0<n<=65536:self.drain_body(n)
                raise ValueError('Choose a dated backup from the list.')
            if not 0<n<=4096:
                if 0<n<=65536:self.drain_body(n)
                raise ValueError('Choose a dated backup from the list.')
            self.connection.settimeout(10)
            try:d=json.loads(self.rfile.read(n))
            except (ValueError,UnicodeDecodeError):raise ValueError('Choose a dated backup from the list.')
            if not isinstance(d,dict):raise ValueError('Choose a dated backup from the list.')
            world.require(isinstance(DB_PATH,str),'The saved-worlds database is not set.')
            path=save_guard.backup_path(DB_PATH,d.get('name'))
            try:raw=path.read_bytes()
            except OSError as exc:raise save_guard.SaveError('That dated backup could not be read.') from exc
            with LOCK:result=recover_database(raw) if RECOVERY is not None else restore_database(raw)
            result['source']=path.name
            self.reply(200,result)
        except save_guard.SpaceError as exc:self.reply(507,dict(error='The save copy cannot be restored: '+str(exc)))
        except save_guard.SaveError as exc:self.reply(400,dict(error='This dated backup cannot be restored: '+str(exc)))
        except (ValueError,TypeError,KeyError) as exc:self.reply(400,dict(error=str(exc)))
        except RuntimeError as exc:self.reply(500,dict(error=str(exc)))
        except Exception:
            logging.exception('Dated backup restore failed')
            self.reply(500,dict(error='The dated backup could not be restored. Your prior saved worlds are retained.'))
    def do_POST(self):
        if self.path=='/lore-pack':return self.lore_pack_post()
        if self.path=='/save-restore':return self.save_restore()
        if self.path=='/save-restore-backup':return self.save_backup_restore()
        if self.path=='/save-backup':return self.save_backup_now()
        try:
            world.require(self.path=='/api','Not found.')
            if RECOVERY is not None:
                self.reply(503,dict(error=save_guard.RECOVERY_NOTICE))
                n=self.request_length()
                if 0<n<=65536:self.drain_body(n)
                return
            origin=self.headers.get('Origin')
            if origin:
                from urllib.parse import urlparse
                world.require(urlparse(origin).netloc==self.headers.get('Host'),'Cross-origin actions are not accepted.')
            world.require(self.headers.get('Content-Type','').split(';')[0]=='application/json','JSON required.')
            n=int(self.headers.get('Content-Length','0'));world.require(0<n<=196608,'Request must be at most 192 KiB.');self.connection.settimeout(10)
            d=json.loads(self.rfile.read(n));world.require(isinstance(d,dict),'JSON object required.')
            world.require(d.get('op')=='particle_import' or n<=65536,'Ordinary requests must be at most 64 KiB.')
            with LOCK:
                result=state_poll(d,True) if d.get('op')=='state' else request(d)
            # State polls use cached reply bytes directly; other results are encoded once in reply().
            # Generation is intentionally outside the state lock; it has no write privileges.
            if isinstance(result,tuple):
                kind,payload=result
                result=dict(prose=NARRATOR.describe(payload),tick=payload['tick'],label='Optional model prose — not authoritative') if kind=='narrate' else dict(intent=NARRATOR.interpret(payload['text'],payload['state']))
            self.reply(200,result)
        except (ValueError,TypeError,KeyError,urllib.error.URLError,TimeoutError) as exc:self.reply(400,dict(error=str(exc)))
        except Exception:
            self.reply(500,dict(error='The server could not complete that operation. Your prior saved state is retained.'))
    def do_PATCH(self):return self.lore_pack_change('update')
    def do_DELETE(self):return self.lore_pack_change('delete')
    def log_message(self,*args):pass

def main():
    global NARRATOR,PULSE_SECONDS,BACKUP_SECONDS
    parser=argparse.ArgumentParser(description='Rose text adventure host')
    parser.add_argument('--host',default='0.0.0.0');parser.add_argument('--port',type=int,default=8778);parser.add_argument('--db');parser.add_argument('--rules',default=str(ROOT/'rules.json'));parser.add_argument('--no-browser',action='store_true');parser.add_argument('--pulse-seconds',type=int,default=30);parser.add_argument('--backup-minutes',type=int,default=30);parser.add_argument('--narrator-url',default=os.getenv('ROSE_NARRATOR_URL',''));parser.add_argument('--narrator-model',default=os.getenv('ROSE_NARRATOR_MODEL','local'));args=parser.parse_args()
    try:engine.load(args.rules)
    except (OSError,ValueError) as exc:parser.error(str(exc))
    if args.pulse_seconds<5:parser.error('World pulses must be at least 5 seconds apart.')
    if args.backup_minutes<0:parser.error('Backup minutes must be zero or more.')
    PULSE_SECONDS=args.pulse_seconds;BACKUP_SECONDS=args.backup_minutes*60;NARRATOR=Narrator(args.narrator_url,args.narrator_model)
    db=Path(args.db) if args.db else Path(os.getenv('LOCALAPPDATA',str(Path.home()/'.local'/'share')))/'Rose'/'worlds.sqlite3';db.parent.mkdir(parents=True,exist_ok=True)
    try:startup_copy,recovery=start_database_or_recover(str(db))
    except save_guard.SaveError as exc:raise SystemExit(str(exc)) from None
    except (OSError,sqlite3.Error) as exc:raise SystemExit(f'Rose could not write its startup save copy beside {db}: {exc}\nKeep the saved worlds file and lore pack and check free disk space and folder permissions, then start Rose again.') from None
    try:http=RoseHTTPServer((args.host,args.port),Handler)
    except OSError as exc:raise SystemExit(f'Cannot open port {args.port}: {exc}. Try --port 8777.')
    lines=[f'ROSE {world.VERSION}']
    if recovery:lines.append(recovery)
    lines.extend([f'Open http://localhost:{args.port}',f'Worlds: {db}'])
    if startup_copy:lines.append(f'Save copy: {startup_copy}')
    lines.append('Keep this window open. Ctrl+C stops the host.')
    print('\n'.join(lines),flush=True)
    worker=threading.Thread(target=run_clock,daemon=True);worker.start()
    backup_worker=threading.Thread(target=run_backups,daemon=True) if BACKUP_SECONDS>0 else None
    if backup_worker:backup_worker.start()
    if not args.no_browser:threading.Timer(.5,lambda:webbrowser.open(f'http://localhost:{args.port}')).start()
    try:signal.signal(signal.SIGTERM,stop_requested)
    except (AttributeError,OSError,ValueError):pass
    try:http.serve_forever()
    except KeyboardInterrupt:pass
    finally:
        STOP.set();worker.join(3)
        if backup_worker:backup_worker.join(3)
        http.server_close()
        clean_copy=clean_stop_copy()
        if clean_copy:print(f'Clean-stop save copy: {clean_copy}',flush=True)
    if DB is not None:DB.close()
if __name__=='__main__':main()
