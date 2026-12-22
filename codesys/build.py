# Builds <Name>.project and <Name>-HMI.project from src/*.st, starting from an
# empty project with a CODESYS Control Win V3 x64 device. Runs in the CODESYS
# script runtime (see Build.cmd). The src folder is the source; the projects
# are generated, so edit src and rebuild. The HMI project also gets the
# operator panel from panel.py, saved as OperatorPanel.export too.
import scriptengine as se
import os,sys,glob,codecs,shutil,tempfile,traceback
here=os.path.dirname(os.path.abspath(globals().get('__file__') or sys.argv[0]))
sys.path.insert(0,here)
import panel
name=os.path.basename(os.path.dirname(here)).split('-')[0]
log=codecs.open(os.path.join(here,'build.log'),'w','utf8')
def note(s):
 log.write(unicode(s)+'\n')
 log.flush()
def tree(o,d=0):
 for c in o.get_children(False):
  note('  '*d+c.get_name())
  tree(c,d+1)
def compile(app):
 for cat in se.system.get_message_categories():se.system.clear_messages(cat)
 app.build()
 ok=False
 for cat in se.system.get_message_categories():
  for o in se.system.get_message_objects(cat,se.Severity.FatalError|se.Severity.Error|se.Severity.Warning):
   note("%s %s %s"%(o.severity,o.position_text,o.text[:200]))
  for m in se.system.get_messages(cat):
   if 'Compile complete' in m:note(m)
   if 'Compile complete -- 0 errors, 0 warnings' in m:ok=True
 if not ok:raise RuntimeError('Build of '+name+' has errors or warnings')
def create(path):
 p=se.projects.create(path,True)
 p.add('Device',4096,'0000 0004','3.5.22.30')   # CODESYS Control Win V3 x64
 dev=p.find('Device',False)[0]
 dev.set_simulation_mode(True)
 app=p.active_application
 app.get_library_manager().add_placeholder('Standard','Standard, * (System)')
 tc=app.create_task_configuration()
 task=tc.create_task('MainTask')
 task.interval='10'
 task.interval_unit='ms'
 programs=[]
 for f in sorted(glob.glob(os.path.join(here,'src','*.st'))):
  text=codecs.open(f,'r','utf-8-sig').read().replace('\r\n','\n')
  decl,sep,impl=text.partition('\n// Implementation\n')
  pou=os.path.splitext(os.path.basename(f))[0]
  head=decl.split()
  if head[0]=='TYPE':obj=app.create_dut(pou)
  elif head[0]=='PROGRAM':
   obj=app.create_pou(name=pou,type=se.PouType.Program)
   if pou!='PLC_PRG':programs.append(pou)
  elif head[0]=='FUNCTION_BLOCK':obj=app.create_pou(name=pou,type=se.PouType.FunctionBlock)
  elif head[0]=='FUNCTION':obj=app.create_pou(name=pou,type=se.PouType.Function,return_type=head[3])
  else:raise ValueError(f)
  obj.textual_declaration.replace(decl.strip('\n').replace('\n','\r\n'))
  if sep:obj.textual_implementation.replace(impl.strip('\n').replace('\n','\r\n'))
 task.pous.add('PLC_PRG')
 for pou in programs:task.pous.add(pou)   # display programs such as PanelText run after PLC_PRG
 return p,app
tmp=tempfile.mkdtemp()
p=None
try:
 for hmi in (False,True):
  file=name+('-HMI' if hmi else '')+'.project'
  path=os.path.join(tmp,file)
  p,app=create(path)
  if hmi:
   note('panel elements: %d'%panel.make(app))
   p.export_native(p.find('OperatorPanel',True),os.path.join(here,'OperatorPanel.export'),recursive=True)
  note('== '+file)
  tree(p)
  compile(app)
  p.save()
  p.close()
  # The IDE offers updates (visualization profile, symbols) in the Project
  # Environment dialog on first open and marks the project as changed.
  # Apply them here, so the project opens clean.
  p=se.projects.open(path,update_flags=se.VersionUpdateFlags.UpdateAll|se.VersionUpdateFlags.SilentMode)
  note('updates on open: %s'%p.dirty)
  if p.dirty:
   compile(p.active_application)
   p.save()
  p.close()
  p=se.projects.open(path,update_flags=se.VersionUpdateFlags.UpdateAll|se.VersionUpdateFlags.SilentMode)
  note('updates on second open: %s'%p.dirty)
  p.close()
  p=None
  shutil.copy(path,os.path.join(here,file))
 note('BUILD PASS')
except:
 note(traceback.format_exc())
 raise
finally:
 if p:p.close()
 log.close()
 shutil.rmtree(tmp,ignore_errors=True)
