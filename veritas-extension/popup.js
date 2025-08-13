// popup.js - Adds fallback injection if content script not yet loaded
document.addEventListener('DOMContentLoaded', () => {
    const $ = id => document.getElementById(id);
    const analyzeBtn = $('analyzeBtn');
    const loading = $('loading');
    const results = $('results');
    const errorBox = $('error');
    const errorMessage = $('errorMessage');
    let startTime = 0;

    analyzeBtn?.addEventListener('click', analyze);

    async function activeTab(){ const [t] = await chrome.tabs.query({active:true,currentWindow:true}); return t; }

    async function analyze(){
        hideError(); hideResults(); showLoading(true); startTime=Date.now();
        const tab = await activeTab();
        if(!tab){ showError('No active tab'); showLoading(false); return; }
        if(/^chrome/i.test(tab.url)){ showError('Cannot analyze browser internal pages'); showLoading(false); return; }
        let extraction;
        try {
            extraction = await send(tab.id,{action:'extractText'});
        } catch(first){
            // try programmatic injection
            try { await chrome.scripting.executeScript({target:{tabId:tab.id}, files:['content.js']}); extraction = await send(tab.id,{action:'extractText'}); }
            catch(second){ showError('Could not establish connection. Receiving end does not exist. Refresh the tab then retry.'); showLoading(false); return; }
        }
        if(!extraction?.success){ showError('Extraction failed: '+(extraction?.error||'unknown')); showLoading(false); return; }
        let resp;
        try { resp = await chrome.runtime.sendMessage({action:'analyzeText', data:extraction}); }
        catch(e){ showError('Background unreachable: '+e.message); showLoading(false); return; }
        if(!resp?.success){ showError('Analysis failed: '+(resp?.error||'unknown')); showLoading(false); return; }
        render(resp.data);
        chrome.runtime.sendMessage({action:'showFactCheckNotification', data:{ trustScore: resp.data.trustScore }});
        showLoading(false);
    }

    function send(tabId,msg){ return new Promise((resolve,reject)=>{ chrome.tabs.sendMessage(tabId,msg,res=>{ if(chrome.runtime.lastError) return reject(new Error(chrome.runtime.lastError.message)); resolve(res); }); }); }

    function render(data){ if(!data) return showError('No data'); updateScore(data.trustScore); const badge=$('methodBadge'); const map={hybrid_model_web:['Hybrid (Model + Web)','rgba(16,185,129,0.15)','\#059669'], web_scrape:['Web Scraping','rgba(59,130,246,0.18)','\#2563eb'], local_comprehensive:['Local Heuristics','rgba(245,158,11,0.18)','\#b45309']}; const mm=map[data.analysisMethod]||map.local_comprehensive; badge.textContent=mm[0]; badge.style.background=mm[1]; badge.style.color=mm[2]; populateFactChecks(data.factChecking,data.details); $('sourceValue').textContent=data.source||'Unknown'; $('sentimentValue').textContent=data.sentiment||'Neutral'; $('categoryValue').textContent=data.category||'News'; $('confidenceValue').textContent=data.details?.classifier?.probabilityFake!=null? Math.round((1-data.details.classifier.probabilityFake)*100)+'%':(data.confidence?data.confidence+'%':'--'); updateContradictions(data.contradictions||[]); $('analysisTime').textContent='Just now'; $('sourcesUsed').textContent=data.factChecking?.sources?.length||0; $('processingTime').textContent=Math.round((Date.now()-startTime)/1000)+'s'; showResults(); }

    function updateScore(score){ const circle=$('scoreCircle'); const val=$('scoreValue'); const label=$('scoreLabel'); val.textContent=score!=null?score:'--'; circle.className='score-circle'; if(score==null){ label.textContent='Not analyzed'; return;} if(score>=70){ circle.classList.add('score-high'); label.textContent='Likely Reliable'; } else if(score>=45){ circle.classList.add('score-medium'); label.textContent='Mixed Indicators'; } else { circle.classList.add('score-low'); label.textContent='Potentially Unreliable'; } }
    function populateFactChecks(fc){ fc=fc||{}; const resEl=$('factCheckResults'); resEl.innerHTML=''; let verified=0, disputed=0; (fc.results||[]).forEach(r=>{ if(r.verdict==='verified') verified++; else if(r.verdict==='disputed') disputed++; resEl.appendChild(factResult(r)); }); $('verifiedCount').textContent=verified; $('disputedCount').textContent=disputed; $('claimsCount').textContent=fc.claimsAnalyzed||(fc.results||[]).length; $('factCheckSources').textContent='Sources: '+(fc.sources?fc.sources.join(', '):'None'); }
    function factResult(r){ const d=document.createElement('div'); d.className='fact-result '+(r.verdict||''); d.innerHTML=`<div class="fact-claim">${escapeHtml(r.claim||'Claim')}</div>`; if(r.matches){ const wrap=document.createElement('div'); wrap.className='fact-matches'; r.matches.slice(0,6).forEach(m=>{ const s=document.createElement('span'); s.className='fact-match'; s.textContent=`${m.source||'Source'}${m.verdict?': '+m.verdict:''}`; if(m.url){ s.style.cursor='pointer'; s.title='Open source'; s.addEventListener('click',()=>chrome.tabs.create({url:m.url})); } wrap.appendChild(s); }); d.appendChild(wrap);} return d; }
    function updateContradictions(list){ const el=$('contradictionsList'); el.innerHTML=''; if(!list.length){ const div=document.createElement('div'); div.className='empty'; div.textContent='No contradiction indicators.'; el.appendChild(div); return; } list.slice(0,6).forEach(c=>{ const x=document.createElement('div'); x.textContent=c; el.appendChild(x); }); }
    function showLoading(b){ loading.style.display=b?'block':'none'; analyzeBtn.disabled=b; }
    function showResults(){ results.style.display='block'; }
    function hideResults(){ results.style.display='none'; }
    function showError(m){ errorBox.style.display='block'; errorMessage.textContent=m; }
    function hideError(){ errorBox.style.display='none'; errorMessage.textContent=''; }
    function escapeHtml(s){ return (s||'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;','\'':'&#39;'}[c])); }
});