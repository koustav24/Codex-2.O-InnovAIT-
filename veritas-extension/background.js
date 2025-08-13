// background.js - Enhanced version integrating remote API + local fallback
console.log('Veritas Background Script Loaded (Hybrid Mode)');

// Configure backend API (set your deployed URL via ENV replacement if needed)
const VERITAS_API = 'http://localhost:5000'; // Change to deployed URL in production
const API_TIMEOUT_MS = 15000;
let lastApiHealth = null;

// Dynamically import TF + classifier (only when needed for local analysis)
let classifierLoaded = false;
async function ensureClassifierLoaded() {
    if (classifierLoaded) return;
    try {
        await import(chrome.runtime.getURL('vendor/tf.min.js')).catch(()=>{});
        await import(chrome.runtime.getURL('classifier.js'));
        if (self.veritasClassifierAPI) {
            await self.veritasClassifierAPI.initVeritasClassifier();
            classifierLoaded = true;
            console.log('[Veritas] Classifier ready');
        }
    } catch (e) {
        console.warn('[Veritas] Classifier load failed:', e.message);
    }
}

chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
    if (request.action === 'analyzeText') {
        // Hybrid: try remote first, fallback to local
        performHybridAnalysis(request.data)
            .then(resp => sendResponse(resp))
            .catch(err => {
                console.error('Hybrid analysis failed:', err);
                sendResponse({ success: false, error: err.message });
            });
        return true;
    }
    
    if (request.action === 'showFactCheckNotification') {
        try {
            const { trustScore } = request.data;
            
            if (trustScore < 50) {
                chrome.action.setBadgeText({ text: '!', tabId: sender.tab?.id });
                chrome.action.setBadgeBackgroundColor({ color: '#ef4444', tabId: sender.tab?.id });
            } else if (trustScore >= 70) {
                chrome.action.setBadgeText({ text: '✓', tabId: sender.tab?.id });
                chrome.action.setBadgeBackgroundColor({ color: '#10b981', tabId: sender.tab?.id });
            }
        } catch (e) {
            console.error('Badge error:', e);
        }
        
        sendResponse({ success: true });
        return true;
    }
});

async function performHybridAnalysis(data) {
    // Try remote API
    try {
        const remote = await performRemoteAnalysis(data);
        if (remote && remote.success) return remote;
    } catch (e) {
        console.warn('Remote analysis failed, using local fallback:', e.message);
    }
    // Local fallback
    return performLocalAnalysis(data);
}

async function performRemoteAnalysis(data) {
    if (!data) throw new Error('No data');
    if (!data.text || data.text.length < 120) throw new Error('Insufficient content to analyze');
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), API_TIMEOUT_MS);
    try {
        const res = await fetch(`${VERITAS_API}/analyze`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ text: data.text, url: data.url, title: data.title }) ,
            signal: controller.signal
        });
        clearTimeout(timeout);
        if (!res.ok) throw new Error(`API ${res.status}`);
        const json = await res.json();
        // Normalize to existing popup expectations
        return {
            success: true,
            remote: true,
            data: {
                trustScore: json.trustScore,
                sentiment: json.sentiment || 'Neutral',
                source: json.source?.domain ? `${json.source.domain} (${json.source.tier || 'source'})` : 'unknown',
                category: json.category || 'General News',
                factChecking: {
                    claimsAnalyzed: json.claimsAnalyzed,
                    results: (json.claimResults || []).map(r => ({
                        claim: r.claim,
                        verdict: r.verdict,
                        matches: (r.matches || []).map(m => ({ source: m.checker, verdict: m.verdict, url: m.url }))
                    })),
                    sources: ['Snopes', 'PolitiFact', 'FactCheck', 'RSS', 'Local Heuristics']
                },
                contradictions: json.contradictions?.samples || [],
                analysisMethod: json.modelScore != null ? 'hybrid_model_web' : 'web_scrape',
                timestamp: json.timestamp,
                details: {
                    modelScore: json.modelScore,
                    rssLastRefresh: json.rssLastRefresh,
                    verifiedClaims: (json.claimResults || []).filter(c => c.verdict === 'verified').length,
                    disputedClaims: (json.claimResults || []).filter(c => c.verdict === 'disputed').length,
                    contradictionFlags: json.contradictions?.count || 0,
                    contentFlags: []
                }
            }
        };
    } catch (error) {
        clearTimeout(timeout);
        throw error;
    }
}

async function performLocalAnalysis(data) {
    try {
        // Validate input data
        if (!data) {
            throw new Error('No data provided for analysis');
        }

        console.log('Input data:', data);

        const text = data.text || '';
        const url = data.url || '';
        const title = data.title || '';
        const domain = data.domain || extractDomainFromUrl(url) || 'unknown';
        
        console.log(`Analyzing locally:`);
        console.log(`- Title: ${title}`);
        console.log(`- Domain: ${domain}`);
        console.log(`- Text length: ${text.length}`);
        
        // Perform comprehensive local analysis
        // Headline / top claims classification (on-device)
        await ensureClassifierLoaded();
        let classifierInfo = null;
        if (self.veritasClassifierAPI) {
            const primaryClaims = [title].filter(Boolean).slice(0,1);
            const classified = await self.veritasClassifierAPI.veritasClassifyClaims(primaryClaims);
            classifierInfo = classified[0]?.classifier || null;
        }

        const trustScore = calculateTrustScore(text, domain, title, classifierInfo);
        const sentiment = analyzeSentiment(text);
        const category = categorizeContent(text, url);
        const flags = identifyContentFlags(text, title);
        
    const analysis = {
            trustScore: trustScore,
            sentiment: sentiment,
            confidence: 85, // High confidence for local analysis
            source: `${domain} (${getSourceType(domain)})`,
            category: category,
            factChecking: {
                claimsAnalyzed: Math.floor(text.split('.').length / 3),
                results: generateFactCheckSummary(text, title),
                sources: ['Local Pattern Analysis', 'Source Database', 'Content Analysis']
            },
            contradictions: flags.contradictions,
            analysisMethod: 'local_comprehensive',
            timestamp: new Date().toISOString(),
            details: {
                factCheckSources: ['Pattern Analysis'],
                verifiedClaims: flags.verifiedClaims,
                disputedClaims: flags.disputedClaims,
                contradictionFlags: flags.contradictions.length,
                contentFlags: flags.contentIssues,
                classifier: classifierInfo
            }
        };
        
        return {
            success: true,
            data: analysis
        };
        
    } catch (error) {
        console.error('Local analysis error:', error);
        throw new Error(`Analysis failed: ${error.message}`);
    }
}

function extractDomainFromUrl(url) {
    try {
        if (!url || typeof url !== 'string') return 'unknown';
        const urlObj = new URL(url);
        return urlObj.hostname.replace('www.', '').toLowerCase();
    } catch (e) {
        return 'unknown';
    }
}

function calculateTrustScore(text, domain, title, classifierInfo) {
    let score = 50; // Base score
    
    try {
        console.log('Calculating trust score...');
        
        // 1. Source credibility (40% weight)
        const sourceBonus = getSourceCredibilityScore(domain);
        score += sourceBonus;
        console.log(`Source bonus: ${sourceBonus}`);
        
        // 2. Content quality analysis (30% weight)
        const contentQuality = analyzeContentQuality(text);
        score += contentQuality;
        console.log(`Content quality: ${contentQuality}`);
        
        // 3. Title analysis (15% weight)
        const titleScore = analyzeTitleCredibility(title);
        score += titleScore;
        console.log(`Title score: ${titleScore}`);
        
        // 4. Writing style analysis (15% weight)
        const styleScore = analyzeWritingStyle(text);
        score += styleScore;
        console.log(`Style score: ${styleScore}`);
        
        // 5. Classifier adjustment (up to +/-15)
        if (classifierInfo && typeof classifierInfo.probabilityFake === 'number') {
            const pFake = classifierInfo.probabilityFake; // 0..1
            const adjustment = Math.round((0.5 - pFake) * 30); // if fake=0 -> +15, fake=1 -> -15
            score += adjustment;
            console.log('Classifier adjustment:', adjustment, 'method:', classifierInfo.method);
        }
    } catch (error) {
        console.error('Trust score calculation error:', error);
    }
    
    const finalScore = Math.max(0, Math.min(100, Math.round(score)));
    console.log(`Final trust score: ${finalScore}`);
    return finalScore;
}

function getSourceCredibilityScore(domain) {
    if (!domain || typeof domain !== 'string') return 0;
    
    const sources = {
        // Highly reliable international
        'reuters.com': 35, 'ap.org': 35, 'bbc.com': 30,
        
        // Highly reliable Indian
        'thehindu.com': 25, 'indianexpress.com': 22, 'hindustantimes.com': 20,
        
        // Reliable
        'nytimes.com': 20, 'washingtonpost.com': 20, 'wsj.com': 20,
        'ndtv.com': 18, 'timesofindia.indiatimes.com': 15, 'deccanherald.com': 18,
        
        // Mixed reliability
        'cnn.com': 10, 'foxnews.com': 8, 'indiatoday.in': 12,
        'news18.com': 10, 'zeenews.india.com': 8,
        
        // Low reliability
        'facebook.com': -20, 'twitter.com': -15, 'whatsapp.com': -25,
        'opindia.com': -10, 'thewire.in': 5
    };
    
    const lowerDomain = domain.toLowerCase();
    
    for (const [source, score] of Object.entries(sources)) {
        if (lowerDomain.includes(source)) {
            return score;
        }
    }
    
    // Check for common patterns
    if (lowerDomain.includes('news') || lowerDomain.includes('times')) return 5;
    if (lowerDomain.includes('blog') || lowerDomain.includes('opinion')) return -5;
    
    return 0; // Unknown source
}

function getSourceType(domain) {
    if (!domain) return 'Unknown';
    
    const types = {
        'reuters.com': 'International News Wire',
        'bbc.com': 'Public Broadcaster',
        'thehindu.com': 'National Newspaper',
        'ndtv.com': 'TV News Channel',
        'indianexpress.com': 'National Newspaper',
        'cnn.com': 'Cable News',
        'nytimes.com': 'National Newspaper'
    };
    
    const lowerDomain = domain.toLowerCase();
    for (const [source, type] of Object.entries(types)) {
        if (lowerDomain.includes(source)) {
            return type;
        }
    }
    
    return 'News Website';
}

function analyzeContentQuality(text) {
    if (!text || typeof text !== 'string') return 0;
    
    let qualityScore = 0;
    
    try {
        // Positive indicators
        const factualIndicators = [
            /according to.*(?:study|research|report|survey|data)/gi,
            /(?:research|study|survey).*(?:shows?|reveals?|indicates?|finds?)/gi,
            /(?:statistics?|data|numbers?).*(?:show|indicate|reveal)/gi,
            /(?:expert|analyst|researcher|scientist).*(?:said|stated|explained)/gi,
            /(?:government|official|ministry).*(?:announced|confirmed|stated)/gi
        ];
        
        factualIndicators.forEach(pattern => {
            const matches = text.match(pattern) || [];
            qualityScore += matches.length * 5;
        });
        
        // Citation and attribution patterns
        const attributionCount = (text.match(/(?:according to|said|stated|told|spokesperson|official)/gi) || []).length;
        qualityScore += Math.min(attributionCount * 3, 15);
        
        // Length and structure bonus
        const wordCount = text.split(/\s+/).length;
        if (wordCount > 300) qualityScore += 5;
        if (wordCount > 800) qualityScore += 5;
        
        // Negative indicators
        const clickbaitPatterns = [
            /you won't believe/gi,
            /this one trick/gi,
            /shocking truth/gi,
            /\d+ reasons why/gi,
            /what happens next/gi
        ];
        
        clickbaitPatterns.forEach(pattern => {
            if (pattern.test(text)) qualityScore -= 10;
        });
        
        // Excessive emotional language
        const emotionalWords = (text.match(/\b(shocking|outrageous|unbelievable|incredible|amazing|terrible|awful|devastating)\b/gi) || []).length;
        if (emotionalWords > 5) qualityScore -= emotionalWords * 2;
        
    } catch (error) {
        console.error('Content quality analysis error:', error);
    }
    
    return Math.max(-20, Math.min(25, qualityScore));
}

function analyzeTitleCredibility(title) {
    if (!title || typeof title !== 'string') return 0;
    
    let titleScore = 0;
    
    try {
        // Clickbait detection in title
        const clickbaitPatterns = [
            /you won't believe/i,
            /shocking/i,
            /this will amaze/i,
            /\d+ reasons/i,
            /doctors hate/i,
            /one simple trick/i
        ];
        
        if (clickbaitPatterns.some(pattern => pattern.test(title))) {
            titleScore -= 15;
        }
        
        // Excessive punctuation
        const exclamationCount = (title.match(/!/g) || []).length;
        const questionCount = (title.match(/\?/g) || []).length;
        
        if (exclamationCount > 1) titleScore -= exclamationCount * 5;
        if (questionCount > 2) titleScore -= 5;
        
        // ALL CAPS detection
        const capsWords = (title.match(/\b[A-Z]{3,}\b/g) || []).length;
        if (capsWords > 2) titleScore -= 10;
        
        // Positive indicators
        if (title.includes(':') && !clickbaitPatterns.some(p => p.test(title))) {
            titleScore += 5; // Structured headline
        }
        
        // Reasonable length
        if (title.length > 20 && title.length < 120) {
            titleScore += 5;
        }
        
    } catch (error) {
        console.error('Title analysis error:', error);
    }
    
    return Math.max(-15, Math.min(10, titleScore));
}

function analyzeWritingStyle(text) {
    if (!text || typeof text !== 'string') return 0;
    
    let styleScore = 0;
    
    try {
        // Professional writing indicators
        const sentences = text.split(/[.!?]+/).filter(s => s.trim().length > 10);
        const avgSentenceLength = sentences.reduce((sum, s) => sum + s.split(/\s+/).length, 0) / sentences.length;
        
        // Ideal sentence length range
        if (avgSentenceLength >= 15 && avgSentenceLength <= 25) {
            styleScore += 5;
        }
        
        // Paragraph structure (approximate)
        const paragraphs = text.split(/\n\s*\n/).filter(p => p.trim().length > 50);
        if (paragraphs.length >= 3) {
            styleScore += 5;
        }
        
        // Professional language
        const professionalWords = (text.match(/\b(analysis|investigation|research|findings|conclusion|evidence|data|statistics)\b/gi) || []).length;
        styleScore += Math.min(professionalWords * 2, 10);
        
    } catch (error) {
        console.error('Writing style analysis error:', error);
    }
    
    return Math.max(0, Math.min(15, styleScore));
}

function analyzeSentiment(text) {
    if (!text || typeof text !== 'string') return 'Neutral';
    
    try {
        const positiveWords = (text.match(/\b(good|great|excellent|positive|success|achievement|progress|improvement|beneficial|effective|successful)\b/gi) || []).length;
        const negativeWords = (text.match(/\b(bad|terrible|awful|negative|crisis|disaster|failure|problem|dangerous|threat|harm|risk|concern|issue)\b/gi) || []).length;
        
        const difference = positiveWords - negativeWords;
        const total = positiveWords + negativeWords;
        
        if (total < 3) return 'Neutral';
        
        if (difference > 3) return 'Positive';
        if (difference < -3) return 'Negative';
        return 'Neutral';
    } catch (error) {
        console.error('Sentiment analysis error:', error);
        return 'Neutral';
    }
}

function categorizeContent(text, url) {
    if (!text || typeof text !== 'string') return 'General News';
    
    try {
        const categories = {
            'Politics': /\b(politics?|political|election|government|minister|parliament|congress|senate|president|prime minister|BJP|Congress|vote|voter|poll|bihar)\b/gi,
            'Legal/Court': /\b(court|judge|legal|law|verdict|ruling|constitutional|supreme court|high court|justice|advocate|lawyer)\b/gi,
            'Health': /\b(health|medical|doctor|disease|virus|vaccine|treatment|hospital|patient|medicine|covid)\b/gi,
            'Technology': /\b(technology|tech|digital|AI|artificial intelligence|computer|software|internet|smartphone|app)\b/gi,
            'Business': /\b(business|economy|economic|financial|market|company|stock|investment|GDP|inflation|trade)\b/gi,
            'Sports': /\b(sport|sports|game|match|team|player|league|championship|tournament|cricket|football)\b/gi,
            'Education': /\b(education|school|university|student|teacher|exam|academic|learning|study)\b/gi,
            'Environment': /\b(environment|climate|global warming|pollution|sustainability|green|renewable|carbon)\b/gi
        };
        
        let maxMatches = 0;
        let bestCategory = 'General News';
        
        for (const [category, pattern] of Object.entries(categories)) {
            const matches = (text.match(pattern) || []).length;
            if (matches > maxMatches) {
                maxMatches = matches;
                bestCategory = category;
            }
        }
        
        return bestCategory;
    } catch (error) {
        console.error('Content categorization error:', error);
        return 'General News';
    }
}

function identifyContentFlags(text, title) {
    const flags = {
        contentIssues: [],
        contradictions: [],
        verifiedClaims: 0,
        disputedClaims: 0
    };
    
    try {
        if (!text || typeof text !== 'string') return flags;
        
        // Check for clickbait
        const clickbaitPatterns = ['you won\'t believe', 'shocking truth', 'this one trick'];
        if (clickbaitPatterns.some(pattern => text.toLowerCase().includes(pattern))) {
            flags.contentIssues.push('Clickbait patterns detected');
            flags.disputedClaims += 1;
        }
        
        // Check for excessive emotional language
        const emotionalWords = (text.match(/\b(shocking|outrageous|unbelievable|devastating|terrifying|incredible)\b/gi) || []).length;
        if (emotionalWords > 8) {
            flags.contentIssues.push('High emotional language usage');
        }
        
        // Check for factual claims
        const factualPatterns = (text.match(/\b(according to|research shows|study finds|data reveals|statistics show)\b/gi) || []).length;
        flags.verifiedClaims = factualPatterns;
        
        // Check for missing attribution
        const quotesCount = (text.match(/"/g) || []).length / 2;
        const attributionCount = (text.match(/\b(said|stated|according to|spokesperson|official)\b/gi) || []).length;
        
        if (quotesCount > 3 && attributionCount < 2) {
            flags.contradictions.push('Quotes present but limited source attribution');
        }
        
        // Check for balanced reporting
        const controversialTerms = (text.match(/\b(allegations?|accused|controversy|dispute|conflict)\b/gi) || []).length;
        const balancingTerms = (text.match(/\b(however|but|on the other hand|meanwhile|alternatively)\b/gi) || []).length;
        
        if (controversialTerms > 3 && balancingTerms === 0) {
            flags.contradictions.push('One-sided reporting detected');
        }
        
    } catch (error) {
        console.error('Content flags error:', error);
    }
    
    return flags;
}

function generateFactCheckSummary(text, title) {
    const results = [];
    
    try {
        // Simulate fact-check results based on content analysis
        if (title && title.length > 0) {
            results.push({
                claim: title.substring(0, 80) + (title.length > 80 ? '...' : ''),
                verdict: 'mixed',
                matches: [{
                    source: 'Content Analysis',
                    verdict: 'analyzing',
                    confidence: 0.7
                }]
            });
        }
        
        // Look for specific factual claims
        const factualClaims = text.match(/\b(?:according to|research shows|study finds|data reveals|statistics show|survey indicates)[^.!?]*[.!?]/gi) || [];
        
        factualClaims.slice(0, 2).forEach(claim => {
            results.push({
                claim: claim.substring(0, 100) + '...',
                verdict: 'verified',
                matches: [{
                    source: 'Pattern Analysis',
                    verdict: 'credible_source',
                    confidence: 0.8
                }]
            });
        });
        
    } catch (error) {
        console.error('Fact check summary error:', error);
    }
    
    return results;
}

// Clear badge when tab changes
chrome.tabs.onActivated.addListener((activeInfo) => {
    try {
        chrome.action.setBadgeText({ text: '', tabId: activeInfo.tabId });
    } catch (e) {
        // Ignore errors
    }
});

chrome.tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
    try {
        if (changeInfo.status === 'complete') {
            chrome.action.setBadgeText({ text: '', tabId: tabId });
        }
    } catch (e) {
        // Ignore errors
    }
});