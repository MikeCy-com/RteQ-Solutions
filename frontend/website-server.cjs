// Production website host for the intended external environment: PORT and API origin are required.
require('dotenv').config();
const express=require('express');const path=require('path');const fs=require('fs/promises');
if(!process.env.PORT||!process.env.REACT_APP_BACKEND_URL)throw new Error('PORT and REACT_APP_BACKEND_URL are required');
const app=express();const dir=path.join(__dirname,'build');
app.use(require('./seo-middleware.cjs')(()=>fs.readFile(path.join(dir,'index.html'),'utf8')));
app.use(express.static(dir,{index:false}));
app.get('*',(req,res)=>res.set('X-Robots-Tag','noindex').sendFile(path.join(dir,'index.html')));
app.listen(Number(process.env.PORT),'0.0.0.0');