import fs from 'node:fs';
import {createRequire} from 'node:module';
import sonar from 'eslint-plugin-sonarjs';
const out=process.argv[2];
const {ESLint}=createRequire(process.cwd()+'/package.json')('eslint');
for (const root of ['vue','uni-app']) {
const lint=new ESLint({cwd:process.cwd()+'/../'+root,overrideConfigFile:process.cwd()+'/eslint.config.mjs',overrideConfig:{plugins:{sonarjs:sonar},rules:{
  complexity:['warn',15],'sonarjs/cognitive-complexity':['warn',15],
  'max-lines-per-function':['warn',{max:100,skipBlankLines:true,skipComments:true}],
  'no-empty':'warn','sonarjs/no-identical-functions':'warn'
}}});
const list=Object.keys(JSON.parse(fs.readFileSync(out+'/paths.json'))).filter(p=>p.startsWith('src/'+root+'/'));
for(let i=0;i<list.length;i+=80){
 const results=await lint.lintFiles(list.slice(i,i+80).map(p=>p.slice(5+root.length)));
 for(const r of results)fs.appendFileSync(out+'/lint.jsonl',JSON.stringify([r.filePath.split('/source/').pop(),r.messages.map(({ruleId,line,endLine,message})=>[ruleId,line,endLine,message])])+'\n');
}
}
