// content.js - streamlined extraction script
console.log('[Veritas] content script active:', location.href);

chrome.runtime.onMessage.addListener((req, sender, sendResponse) => {
    if (req.action === 'extractText') {
        try {
            const data = extractPageContent();
            sendResponse(data);
        } catch (e) {
            sendResponse({ success:false, error: e.message||'Extraction failed' });
        }
        return true; // async
    }
});

function extractPageContent(){
    const article = extractArticle();
    return article;
}

function extractArticle(){
    const url = location.href;
    const domain = location.hostname;
    let title = '';
    const titleSelectors=['h1','.headline','.article-title','.post-title','.entry-title','.story-headline','[data-testid="headline"]','.title'];
    for (const sel of titleSelectors){
        const el=document.querySelector(sel);
        if(el && el.textContent.trim().length>5){title=clean(el.textContent);break;}
    }
    if(!title && document.title) title=clean(document.title.split('|')[0]);

    const selectors=[
        'article','[role="article"]','.article-content','.post-content','.entry-content','.story-body','.article-body',
        '.content','main .content','.main-content','.post-body','.entry-body','[data-testid="article-body"]','.story-content',
        '.story__content','.ins_storybody','#ins_storybody','.story__text','.lyt-article-body','.storyDetail','.detail','.storyParagraphs',
        '.article_body','.story_txt','.Normal'
    ];
    const pieces=[];
    for(const sel of selectors){
        document.querySelectorAll(sel).forEach(n=>{const txt=sectionText(n); if(txt.length>120) pieces.push(txt);});
        if(pieces.join('\n').length>1200) break;
    }
    if(!pieces.length){
        const paras=Array.from(document.querySelectorAll('p')).map(p=>p.innerText.trim()).filter(t=>t.split(/\s+/).length>6 && !navText(t));
        pieces.push(...paras);
    }
    const body=clean(pieces.join('\n'));
    const wc=body?body.split(/\s+/).length:0;
    if(wc<30) return { success:false, error:'No substantial article text found', url, domain };
    return { success:true, text:body, title, url, domain, wordCount:wc };
}

function sectionText(node){
    if(!node) return '';
    const clone=node.cloneNode(true);
    clone.querySelectorAll('script,style,nav,aside,form,header,footer,iframe,figure').forEach(e=>e.remove());
    return clean(clone.innerText||'');
}

function navText(t){
    if(!t) return true; const lower=t.toLowerCase();
    const bad=['subscribe','newsletter','advertisement','sponsored','cookie','privacy','related articles'];
    return bad.some(k=>lower.includes(k)) || t.length<25;
}

function clean(t){
    return (t||'').replace(/[\u200B-\u200D\uFEFF]/g,'').replace(/\s+/g,' ').trim();
}

if (typeof module!=='undefined') module.exports={ extractPageContent, extractArticle };