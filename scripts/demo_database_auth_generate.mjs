import { readFileSync, writeFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { generateKyselySchema } from 'auth/api';
import { jwt } from 'better-auth/plugins';
import { Kysely, PostgresAdapter, PostgresQueryCompiler } from 'kysely';
const probes = [];
const connection = {
  async executeQuery(query) {
    const q = query.sql.replace(/\s+/g, ' ').trim();
    probes.push({sql:q, parameters:query.parameters});
    if (q === 'SHOW search_path') return {rows:[{search_path:'personai_auth'}]};
    if (q === 'SELECT schema_name FROM information_schema.schemata WHERE schema_name = $1' && query.parameters[0] === 'personai_auth') return {rows:[{schema_name:'personai_auth'}]};
    if (q === "SELECT table_name FROM information_schema.tables WHERE table_schema = $1 AND table_type = 'BASE TABLE'" && query.parameters[0] === 'personai_auth') return {rows:[]};
    throw new Error('UNEXPECTED DATABASE OPERATION');
  },
  async *streamQuery() { throw new Error('STREAM FORBIDDEN'); }
};
const dialect = {
  createAdapter: () => new PostgresAdapter(),
  createQueryCompiler: () => new PostgresQueryCompiler(),
  createIntrospector: () => ({async getTables(){probes.push({fixture:'empty dedicated schema'});return [];}}),
  createDriver: () => ({async init(){},async acquireConnection(){return connection;},async releaseConnection(){},async destroy(){},async beginTransaction(){throw Error('TRANSACTION FORBIDDEN');},async commitTransaction(){throw Error('TRANSACTION FORBIDDEN');},async rollbackTransaction(){throw Error('TRANSACTION FORBIDDEN');}})
};
const options = {
  appName:'PersonAI', database:{db:new Kysely({dialect}),type:'postgres'},
  emailAndPassword:{enabled:true,minPasswordLength:8},
  advanced:{database:{generateId:'uuid'}},
  plugins:[jwt({jwt:{issuer:'http://127.0.0.1:3100',audience:'personai-api',expirationTime:'15m',getSubject:session=>session.user.id,definePayload:({user})=>({email:user.email,name:user.name})},jwks:{rotationInterval:60*60*24*30,gracePeriod:60*60*24*30}})]
};
for (const name of ['auth','better-auth','kysely']) {
 const version=JSON.parse(readFileSync(new URL(`./node_modules/${name}/package.json`,import.meta.url))).version;
 if (version !== (name==='kysely'?'0.28.17':'1.6.9')) throw Error('VERSION MISMATCH');
}
const result = await generateKyselySchema({options,file:'auth.generated.sql'});
const second = await generateKyselySchema({options,file:'auth.generated.sql'});
if(result.code !== second.code) throw Error('NONDETERMINISTIC');
writeFileSync('auth.generated.sql',result.code+'\n');
writeFileSync('generation-receipt.json',JSON.stringify({status:'NOT APPROVED',method:'Exact auth@1.6.9 generateKyselySchema API; synthetic empty PostgreSQL catalog; no real driver or betterAuth initialization',versions:{auth:'1.6.9',betterAuth:'1.6.9',kysely:'0.28.17'},secretProvided:false,network:'OS DENIED',deterministicDoubleGeneration:true,sha256:createHash('sha256').update(result.code+'\n').digest('hex'),probes},null,2)+'\n');
