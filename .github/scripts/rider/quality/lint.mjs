import fs from 'node:fs';
import {createRequire} from 'node:module';
import sonar from 'eslint-plugin-sonarjs';
const out=process.argv[2];
const req=createRequire(process.cwd()+'/package.json');
const {ESLint}=req('eslint');
const lint=new ESLint({overrideConfig:{plugins:{sonarjs:sonar},rules:{
  complexity:['warn',15],'sonarjs/cognitive-complexity':['warn',15],
  'max-lines-per-function':['warn',{max:100,skipBlankLines:true,skipComments:true}],
  'no-empty':'warn','sonarjs/no-identical-functions':'warn','max-depth':['warn',4],
  'no-duplicate-imports':'warn','no-unreachable':'warn','sonarjs/no-duplicated-branches':'warn'
}}});
const list=Object.keys(JSON.parse(fs.readFileSync(out+'/paths.json'))).filter(p=>p.startsWith('src/vue/'));
for(const file of list){
 const path=file.slice(8),s=fs.readFileSync(path,'utf8');
 const tsx=path.endsWith('.vue')&&/<script\b[^>]*lang=["']tsx["']/.test(s);
 let code=s;
 if(tsx) {
   const block=/<script\b[^>]*lang=["']tsx["'][^>]*>([\s\S]*?)<\/script>/.exec(s);
   if(block) code='\n'.repeat(s.slice(0,block.index).split('\n').length-1)+block[1];
 }
 const [r]=await lint.lintText(code,{filePath:tsx?path+'.tsx':path});
 const issues=r.messages.filter(m=>m.ruleId||m.fatal).map(({ruleId,line,endLine,message})=>[ruleId,line,endLine,message]);
 fs.appendFileSync(out+'/lint.jsonl',JSON.stringify([file,issues,tsx])+'\n');
}
