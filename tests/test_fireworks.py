import json
from pathlib import Path
import shutil, subprocess, unittest
import test_runtime as fixtures
from layout import COLORS

class FireworksSettingsTests(unittest.TestCase):
    setUp=fixtures.RuntimeTests.setUp
    setUpBase=fixtures.RuntimeTests.setUpBase
    tearDown=fixtures.RuntimeTests.tearDown
    post=fixtures.RuntimeTests.post
    login=fixtures.RuntimeTests.login
    event=fixtures.RuntimeTests.event

    def test_save_and_live_test_use_separate_effect_settings(self):
        colors={key:value[1] for key,value in COLORS.items()}
        response=self.post(self.client,'/party/layout',revision=1,**colors,
                           fireworks_light_fps='10',fireworks_original_particles='70',new_year_effect='original',
                           fireworks_light_explosion_size='150',fireworks_original_explosion_size='200',fireworks_original_rocket_size='175',
                           fireworks_light_spark_size='150',fireworks_light_spark_brightness='175',
                           fireworks_original_spark_size='200',fireworks_original_spark_brightness='225')
        self.assertEqual(response.status_code,302)
        state=self.client.get('/party/monitor/state').json['newYear']
        self.assertEqual(state['fireworks']['light']['fps'],10)
        self.assertEqual(state['fireworks']['original']['particles'],70)
        self.assertEqual(state['fireworks']['light']['explosion_size'],150)
        self.assertEqual(state['fireworks']['original']['explosion_size'],200)
        self.assertEqual(state['fireworks']['original']['rocket_size'],175)
        self.assertEqual(state['fireworks']['light']['spark_size'],150)
        self.assertEqual(state['fireworks']['light']['spark_brightness'],175)
        self.assertEqual(state['fireworks']['original']['spark_size'],200)
        self.assertEqual(state['fireworks']['original']['spark_brightness'],225)
        response=self.post(self.client,'/party/layout',revision=2,action='new_year_test',fireworks_original_fps='15')
        self.assertEqual(response.status_code,302)
        state=self.client.get('/party/monitor/state').json['newYear']
        self.assertEqual(state['fireworks']['original']['fps'],15)
        self.assertEqual(state['fireworks']['original']['particles'],70)
        self.assertEqual(state['fireworks']['light']['explosion_size'],150)
        self.assertEqual(state['fireworks']['original']['explosion_size'],200)
        self.assertEqual(state['fireworks']['original']['rocket_size'],175)
        self.assertEqual(state['fireworks']['light']['spark_size'],150)
        self.assertEqual(state['fireworks']['light']['spark_brightness'],175)
        self.assertEqual(state['fireworks']['original']['spark_size'],200)
        self.assertEqual(state['fireworks']['original']['spark_brightness'],225)
        self.assertEqual(self.post(self.client,'/party/layout',revision=3,action='new_year_test_stop').status_code,302)
        self.assertEqual(self.client.get('/party/monitor/state').json['newYear']['fireworks']['original']['fps'],25)
        page=self.client.get('/party/monitor').get_data(as_text=True)
        self.assertNotIn('firework-new.netlify.app',page)
        self.assertNotIn('<iframe',page)

    def test_saving_size_updates_running_preview_without_restarting_countdown(self):
        colors={key:value[1] for key,value in COLORS.items()}
        self.assertEqual(self.post(self.client,'/party/layout',revision=1,action='new_year_test',
                                  new_year_effect='original',fireworks_original_explosion_size='100').status_code,302)
        before=self.client.get('/party/monitor/state').json['newYear']
        self.assertEqual(self.post(self.client,'/party/layout',revision=2,**colors,
                                  new_year_effect='original',fireworks_original_explosion_size='250').status_code,302)
        after=self.client.get('/party/monitor/state').json['newYear']
        self.assertEqual(after['fireworks']['original']['explosion_size'],250)
        self.assertEqual((after['start'],after['midnight'],after['end']),
                         (before['start'],before['midnight'],before['end']))

    def test_invalid_limits_leave_settings_unchanged(self):
        colors={key:value[1] for key,value in COLORS.items()}
        for field,value in [('fps','31'),('scale','0'),('particles','101'),('max_particles','501'),('max_rockets','3'),('interval','-1'),('fps','nan'),('explosion_size','49'),('explosion_size','251'),('rocket_size','0'),('rocket_size','300'),('spark_size','49'),('spark_size','301'),('spark_brightness','49'),('spark_brightness','251')]:
            for action in ('save','new_year_test'):
                with self.subTest(field=field,value=value,action=action):
                    response=self.post(self.client,'/party/layout',revision=1,action=action,**colors,**{'fireworks_original_'+field:value})
                    self.assertEqual(response.status_code,400)
        self.assertEqual(self.client.get('/party/monitor/state').json['newYear']['fireworks']['original']['fps'],25)

@unittest.skipUnless(shutil.which('node'),'Node.js required')
class FireworksEngineTests(unittest.TestCase):
    def test_resource_limits_lifecycle_and_both_local_renderers(self):
        source=(Path(__file__).resolve().parents[1]/'templates/fireworks_engine.js').read_text(encoding='utf-8-sig')
        mock='''
const assert=require('node:assert/strict');let queue=new Map(),seq=0,strokes=0,arcs=0,points=[],widths=[],sparkX=[],lineFrom=[],lineTo=[];
global.innerWidth=1920;global.innerHeight=1080;
global.document={hidden:false,addEventListener(){}};
const reduced={matches:false,addEventListener(){}};
global.matchMedia=()=>reduced;
global.requestAnimationFrame=fn=>{queue.set(++seq,fn);return seq};
global.cancelAnimationFrame=id=>queue.delete(id);
const ctx={clearRect(){},fillRect(){},beginPath(){},moveTo(x,y){lineFrom=[x,y]},lineTo(x,y){lineTo=[x,y]},stroke(){strokes++;widths.push(this.lineWidth);if(this.lineWidth===1.2)sparkX.push(lineFrom[0],lineTo[0])},arc(x,y){arcs++;points.push([x,y])},fill(){}};
const canvas={width:0,height:0,getContext:()=>ctx};
function tick(t){const tasks=[...queue.values()];queue.clear();tasks.forEach(fn=>fn(t));}
const effect=createFireworks(canvas);
for(const mode of ['light','original']){
 effect.update(true,mode,{fps:25,scale:60,particles:100,max_particles:50,max_rockets:2,interval:400});
 for(let t=0;t<120000;t+=40){tick(t);const s=effect.stats();assert(s.particles<=50);assert(s.rockets<=2);assert(queue.size<=1);}
 assert.equal(canvas.width,1152);assert.equal(canvas.height,648);
 effect.update(false);assert.equal(queue.size,0);assert.equal(effect.stats().particles,0);assert.equal(effect.stats().rockets,0);
}
assert(strokes>0);assert(arcs>0);
effect.update(true,'original');document.hidden=true;tick(200000);assert.equal(queue.size,0);assert.equal(effect.stats().active,false);
document.hidden=false;effect.update(true,'original');assert.equal(queue.size,1);
reduced.matches=true;tick(200040);assert.equal(queue.size,0);
effect.update(true,'light');assert.equal(queue.size,0);
reduced.matches=false;effect.stop();Math.random=()=>.5;
const spread=[],rocketWidths=[];
for(const size of [100,200]){
 points=[];effect.update(true,'light',{explosion_size:size});tick(0);
 spread.push(points[0][0]-canvas.width/2);effect.stop();
 widths=[];effect.update(true,'original',{rocket_size:size});tick(0);
 rocketWidths.push(widths[0]);effect.stop();
}
assert(Math.abs(spread[1]-2*spread[0])<1e-8);
assert.equal(rocketWidths[1],2*rocketWidths[0]);
// Compare the entire rocket explosion diameter at identical random choices and resolution.
const spans=[];
for(const size of [100,250]){
 sparkX=[];effect.update(true,'original',{explosion_size:size,max_rockets:1,interval:6000});
 for(let t=0;t<5000;t+=40)tick(t);
 assert(sparkX.length>100);spans.push(Math.max(...sparkX)-Math.min(...sparkX));effect.stop();
}
assert(Math.abs(spans[1]/spans[0]-2.5)<1e-8,JSON.stringify(spans));

'''
        result=subprocess.run([shutil.which('node')],input=(mock.split('const effect=')[0]+source+'\nconst effect='+mock.split('const effect=')[1]).encode('utf-8'),capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr.decode('utf-8'))

    def test_spark_size_and_brightness_in_both_effects(self):
        source=(Path(__file__).resolve().parents[1]/'templates/fireworks_engine.js').read_text(encoding='utf-8')
        checks=r"""
const assert=require('node:assert/strict');let queue=new Map(),seq=0,draws=[],radius=0;
global.innerWidth=1920;global.innerHeight=1080;
global.document={hidden:false,addEventListener(){}};
global.matchMedia=()=>({matches:false,addEventListener(){}});
global.requestAnimationFrame=fn=>{queue.set(++seq,fn);return seq};
global.cancelAnimationFrame=id=>queue.delete(id);Math.random=()=>.5;
const ctx={clearRect(){},fillRect(){},beginPath(){},moveTo(){},lineTo(){},
 stroke(){if(this.lineWidth!==1.5)draws.push({alpha:this.globalAlpha,size:this.lineWidth})},
 arc(x,y,r){radius=r},fill(){draws.push({alpha:this.globalAlpha,size:radius})}};
const canvas={width:0,height:0,getContext:()=>ctx},effect=createFireworks(canvas);
function tick(t){const tasks=[...queue.values()];queue.clear();tasks.forEach(fn=>fn(t));}
for(const mode of ['light','original']){
 const samples=[];
 for(const gain of [100,200]){
  draws=[];effect.update(true,mode,{fps:25,max_rockets:1,interval:6000,spark_size:gain,spark_brightness:gain});
  for(let t=0;t<5000;t+=40)tick(t);
  samples.push(draws);effect.stop();
 }
 assert(samples[0].length>100);assert.equal(samples[0].length,samples[1].length);
 const index=samples[0].findIndex(x=>x.alpha>.2&&x.alpha<.5);assert(index>=0);
 const before=samples[0][index],after=samples[1][index];
 assert(Math.abs(after.size-2*before.size)<1e-8,mode);
 assert(Math.abs(after.alpha-2*before.alpha)<1e-8,mode);
 assert(samples[1].every(x=>Number.isFinite(x.alpha)&&x.alpha>=0&&x.alpha<=1));
 assert(samples[1].some(x=>x.alpha<.1)); // Still fades out at the end.
}
"""
        result=subprocess.run([shutil.which('node')],input=(source+'\n'+checks).encode('utf-8'),capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr.decode('utf-8'))
