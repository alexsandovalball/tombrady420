const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const { test } = require('node:test');
const source = fs.readFileSync(path.join(__dirname, '..', 'webapp', 'media-previews.js'), 'utf8');
function fixture(healthy=false, brokenFallback=false) {
    const media=[],fallbacks=[],listeners={},images=[];
    const doc = {
        readyState:'loading',
        addEventListener(type,fn,capture){listeners[type]={fn,capture};},
        querySelectorAll(selector){return selector.startsWith('img') ? images : [];}
    };
    const context={document:doc,location:{origin:'https://fixture.invalid'},URL,Date};
    context.window=context;
    vm.runInNewContext(source,context);
    function make(i,success=healthy,early=false){
        let value='';
        const image={tagName:'IMG',dataset:{fallbackSrc:'/fallback.svg'},complete:false,naturalWidth:0,
            classList:{add(){}},addEventListener(){},getAttribute(key){return key==='src'?value:null;}};
        const fail=()=>listeners.error?.fn({target:image});
        Object.defineProperty(image,'src',{get:()=>value,set:url=>{
            value=url;image.complete=true;
            if(url.startsWith('/media/')){
                media.push(url);image.naturalWidth=success?1:0;
                if(!success)fail();
            }else{
                fallbacks.push(url);image.naturalWidth=brokenFallback?0:1;
                if(brokenFallback)fail();
            }
        }});
        images.push(image);
        if(early){image.complete=true;image.naturalWidth=success?1:0;value='/media/'+i;media.push(value);}
        else image.src='/media/'+i;
        return image;
    }
    for(let i=0;i<12;i++)make(i,healthy,i===0);
    listeners.DOMContentLoaded.fn();
    return {media,fallbacks,images,make,listeners};
}
test('passive failed media loads one fallback, without automatic retries',()=>{
    const f=fixture();
    assert.equal(f.media.length,12);assert.equal(f.fallbacks.length,12);
    assert.equal(f.listeners.error.capture,true);
    assert(f.images.every(x=>x.dataset.mediaFallbackApplied==='1'));
    const click=f.make('explicit-click',true);
    assert.equal(click.naturalWidth,1);assert.equal(f.media.length,13);
});
test('healthy assets never request a placeholder',()=>{
    const f=fixture(true);assert.equal(f.media.length,12);assert.equal(f.fallbacks.length,0);
});
test('even a broken placeholder cannot trigger a retry loop',()=>{
    const f=fixture(false,true);assert.equal(f.media.length,12);assert.equal(f.fallbacks.length,12);
});
test('all public templates share the fallback handler rather than independent loops',()=>{
    for(const name of ['category.html','localized_home.html','product.html']){
        const html=fs.readFileSync(path.join(__dirname,'..','webapp',name),'utf8');
        assert(html.includes('media-previews.js?v=20261222-no-retry-storm'));
        assert(!html.includes('retryMediaElement'));
        assert(!html.includes('retryProductPreview'));
        assert(html.includes('data-fallback-src'));
    }
});
