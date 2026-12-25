import assert from "node:assert/strict";
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { resolve, sep, extname } from "node:path";
import { chromium } from "@playwright/test";
const root=resolve("web/dist");
const types={".html":"text/html",".js":"text/javascript",".css":"text/css",".png":"image/png",".svg":"image/svg+xml"};
const server=createServer(async(req,res)=>{
  try {
    const rel=new URL(req.url,"http://localhost").pathname;
    const file=resolve(root,"."+ (rel==="/" ? "/index.html":rel));
    if(!file.startsWith(root+sep)) {res.writeHead(404).end();return;}
    const bytes=await readFile(file);
    res.writeHead(200,{"Content-Type":types[extname(file)]||"application/octet-stream"}).end(bytes);
  } catch {res.writeHead(404).end();}
});
await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
let browser;
try{
  browser=await chromium.launch({headless:true});
  const page=await browser.newPage();
  const requests=[];
  page.on("request",request=>requests.push(request.url()));
  const origin="http://127.0.0.1:"+server.address().port;
  await page.route("**/*",route=>route.request().url().startsWith(origin+"/")?route.continue():route.abort());
  const response=await page.goto(origin);
  assert.equal(response.status(),200);
  await page.getByRole("heading",{name:"Local learning analytics, inspectable evidence."}).waitFor();
  await page.locator("img").evaluate(img=>img.decode());
  assert.equal(await page.locator("form,input[type=file]").count(),0);
  await page.getByText("Read-only hosted preview",{exact:false}).waitFor();
  assert.equal(requests.some(url=>new URL(url).pathname.startsWith("/api")),false);
  assert.equal(requests.some(url=>!url.startsWith(origin+"/")),false);
  console.log("Hosted preview: actual built page and screenshot, no API, upload or external requests");
}finally{if(browser)await browser.close();await new Promise(resolve=>server.close(resolve));}
