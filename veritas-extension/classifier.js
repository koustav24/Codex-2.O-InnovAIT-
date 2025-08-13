// classifier.js - On-device TensorFlow.js headline/claim classifier integration
// Lightweight logistic-like model implemented manually OR load a tfjs Layers model if provided.
// Falls back to heuristic scoring if tf unavailable.

let veritasClassifier = {
  ready: false,
  model: null,
  vocab: {},
  idf: {},
};

// Simple vocabulary & weights (placeholder). In production supply a proper model.json & weights.
const VOCAB = ['fake','hoax','claim','study','research','according','reports','official','data','percent','alleged','viral','fact','true','false','misleading'];
const WEIGHTS = {
  bias: -0.4,
  weights: {
    fake: -1.2,
    hoax: -1.1,
    claim: -0.2,
    study: 0.35,
    research: 0.4,
    according: 0.25,
    reports: 0.3,
    official: 0.3,
    data: 0.35,
    percent: 0.3,
    alleged: -0.6,
    viral: -0.5,
    fact: 0.5,
    true: 0.6,
    false: -0.8,
    misleading: -0.9
  }
};

async function initVeritasClassifier() {
  if (veritasClassifier.ready) return;
  try {
    if (typeof tf !== 'undefined') {
      // Optionally load external model if present at /model/model.json
      try {
        veritasClassifier.model = await tf.loadLayersModel(chrome.runtime.getURL('model/model.json'));
        veritasClassifier.ready = true;
        console.log('[VeritasClassifier] Loaded external TF model');
        return;
      } catch (e) {
        console.log('[VeritasClassifier] External model not found, using heuristic weights');
      }
    }
  } catch (err) {
    console.warn('[VeritasClassifier] TF init skipped:', err.message);
  }
  veritasClassifier.vocab = VOCAB.reduce((acc,w,i)=>{acc[w]=i;return acc;},{});
  veritasClassifier.ready = true;
}

function sigmoid(x){return 1/(1+Math.exp(-x));}

function classifyHeadlineOrClaim(text) {
  if(!text || typeof text !== 'string') return { probabilityFake: 0.5, method: 'none' };
  if (veritasClassifier.model && typeof tf !== 'undefined') {
    const cleaned = text.toLowerCase().replace(/[^a-z0-9 %]/g,' ');
    const tokens = cleaned.split(/\s+/).filter(t=>t.length>2).slice(0,40);
    // Simple bag-of-words embedding
    const vector = new Array(VOCAB.length).fill(0);
    tokens.forEach(t=>{ const idx = veritasClassifier.vocab[t]; if(idx!=null) vector[idx]+=1; });
    const input = tf.tensor2d([vector]);
    const pred = veritasClassifier.model.predict(input);
    const val = Array.isArray(pred)?pred[0]:pred; 
    const prob = val.dataSync()[0];
    input.dispose(); val.dispose();
    return { probabilityFake: prob, method: 'tf-model' };
  }
  // Heuristic linear model
  const lower = text.toLowerCase();
  let z = WEIGHTS.bias;
  for (const [word, w] of Object.entries(WEIGHTS.weights)) {
    if (lower.includes(word)) z += w;
  }
  // Penalty for ALL CAPS / sensational words
  if (/!/.test(text)) z -= 0.3;
  if (/(shocking|unbelievable|must see|exposed)/i.test(text)) z -= 0.8;
  const probFake = sigmoid(-z); // invert so positive features (credibility) reduce fake prob
  return { probabilityFake: probFake, method: 'heuristic-linear' };
}

// Public API for background.js
async function veritasClassifyClaims(claims) {
  await initVeritasClassifier();
  return claims.map(c => ({
    claim: c,
    classifier: classifyHeadlineOrClaim(c)
  }));
}

// Expose globally
self.veritasClassifierAPI = { initVeritasClassifier, classifyHeadlineOrClaim, veritasClassifyClaims };

console.log('[VeritasClassifier] Script injected');
