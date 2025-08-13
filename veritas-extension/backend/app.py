from flask import Flask, request, jsonify
from flask_cors import CORS
import requests
from bs4 import BeautifulSoup
import re
import json
import time
from datetime import datetime, timedelta
import threading
import feedparser
import spacy
from textblob import TextBlob
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
import pickle
import os
from urllib.parse import urljoin, urlparse
import logging

app = Flask(__name__)
CORS(app)

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Load spaCy model for advanced NLP
try:
    nlp = spacy.load("en_core_web_sm")
except OSError:
    logger.warning("spaCy model not found. Install with: python -m spacy download en_core_web_sm")
    nlp = None

# Global cache for fact-check data
FACT_CHECK_CACHE = {}
RSS_CACHE_EXPIRY = 3600  # 1 hour
LAST_RSS_UPDATE = 0

# Enhanced source credibility database with extensive fake/unreliable sites
ENHANCED_SOURCE_CREDIBILITY = {
    # Tier 1 - Highest credibility (35-40 points)
    'reuters.com': {'score': 40, 'type': 'International News Wire', 'bias': 'center'},
    'ap.org': {'score': 40, 'type': 'News Wire', 'bias': 'center'},
    'bbc.com': {'score': 38, 'type': 'Public Broadcaster', 'bias': 'center-left'},
    'npr.org': {'score': 35, 'type': 'Public Radio', 'bias': 'center-left'},
    'pbs.org': {'score': 36, 'type': 'Public Broadcasting', 'bias': 'center'},
    'afp.com': {'score': 37, 'type': 'International News Wire', 'bias': 'center'},
    
    # Tier 2 - High credibility (25-34 points)
    'nytimes.com': {'score': 32, 'type': 'National Newspaper', 'bias': 'center-left'},
    'washingtonpost.com': {'score': 30, 'type': 'National Newspaper', 'bias': 'center-left'},
    'wsj.com': {'score': 31, 'type': 'National Newspaper', 'bias': 'center-right'},
    'guardian.com': {'score': 28, 'type': 'International Newspaper', 'bias': 'center-left'},
    'economist.com': {'score': 33, 'type': 'International Magazine', 'bias': 'center'},
    'factcheck.org': {'score': 34, 'type': 'Fact Checker', 'bias': 'center'},
    'snopes.com': {'score': 33, 'type': 'Fact Checker', 'bias': 'center'},
    'politifact.com': {'score': 32, 'type': 'Fact Checker', 'bias': 'center'},
    
    # Tier 3 - Good credibility (15-24 points)
    'thehindu.com': {'score': 24, 'type': 'National Newspaper', 'bias': 'center-left'},
    'indianexpress.com': {'score': 22, 'type': 'National Newspaper', 'bias': 'center'},
    'hindustantimes.com': {'score': 20, 'type': 'National Newspaper', 'bias': 'center'},
    'deccanherald.com': {'score': 18, 'type': 'Regional Newspaper', 'bias': 'center'},
    'cnn.com': {'score': 18, 'type': 'Cable News', 'bias': 'center-left'},
    'msnbc.com': {'score': 15, 'type': 'Cable News', 'bias': 'left'},
    'foxnews.com': {'score': 16, 'type': 'Cable News', 'bias': 'right'},
    'cbsnews.com': {'score': 20, 'type': 'Broadcast News', 'bias': 'center-left'},
    'abcnews.go.com': {'score': 19, 'type': 'Broadcast News', 'bias': 'center-left'},
    
    # Tier 4 - Moderate credibility (5-14 points)
    'ndtv.com': {'score': 14, 'type': 'TV News Channel', 'bias': 'center-left'},
    'timesofindia.indiatimes.com': {'score': 12, 'type': 'National Newspaper', 'bias': 'center'},
    'indiatoday.in': {'score': 10, 'type': 'News Magazine', 'bias': 'center'},
    'news18.com': {'score': 8, 'type': 'TV News Channel', 'bias': 'center-right'},
    'zeenews.india.com': {'score': 6, 'type': 'TV News Channel', 'bias': 'right'},
    'republicworld.com': {'score': 5, 'type': 'TV News Channel', 'bias': 'right'},
    
    # Tier 5 - Low credibility (0 to -4 points)
    'thewire.in': {'score': -2, 'type': 'Digital Media', 'bias': 'left'},
    'scroll.in': {'score': 0, 'type': 'Digital Media', 'bias': 'center-left'},
    'opindia.com': {'score': -4, 'type': 'Opinion Blog', 'bias': 'right'},
    'swarajyamag.com': {'score': -3, 'type': 'Opinion Magazine', 'bias': 'right'},
    
    # Tier 6 - Social Media & User-Generated (-5 to -14 points)
    'facebook.com': {'score': -12, 'type': 'Social Media', 'bias': 'varies'},
    'twitter.com': {'score': -10, 'type': 'Social Media', 'bias': 'varies'},
    'x.com': {'score': -10, 'type': 'Social Media', 'bias': 'varies'},
    'instagram.com': {'score': -8, 'type': 'Social Media', 'bias': 'varies'},
    'whatsapp.com': {'score': -14, 'type': 'Messaging Platform', 'bias': 'varies'},
    'telegram.org': {'score': -12, 'type': 'Messaging Platform', 'bias': 'varies'},
    'reddit.com': {'score': -6, 'type': 'Social Forum', 'bias': 'varies'},
    'youtube.com': {'score': -8, 'type': 'Video Platform', 'bias': 'varies'},
    
    # Tier 7 - Unreliable/Biased (-15 to -24 points)
    'breitbart.com': {'score': -18, 'type': 'Political Blog', 'bias': 'right'},
    'dailymail.co.uk': {'score': -15, 'type': 'Tabloid', 'bias': 'right'},
    'huffpost.com': {'score': -16, 'type': 'Digital Media', 'bias': 'left'},
    'buzzfeed.com': {'score': -20, 'type': 'Entertainment', 'bias': 'left'},
    'vox.com': {'score': -15, 'type': 'Digital Media', 'bias': 'left'},
    'slate.com': {'score': -17, 'type': 'Digital Magazine', 'bias': 'left'},
    'dailywire.com': {'score': -19, 'type': 'Political Blog', 'bias': 'right'},
    'newsmax.com': {'score': -22, 'type': 'Cable News', 'bias': 'right'},
    'oann.com': {'score': -24, 'type': 'Cable News', 'bias': 'right'},
    
    # Tier 8 - Fake News/Misinformation (-25 to -39 points)
    'infowars.com': {'score': -35, 'type': 'Conspiracy', 'bias': 'right'},
    'naturalnews.com': {'score': -30, 'type': 'Pseudoscience', 'bias': 'varies'},
    'globalresearch.ca': {'score': -28, 'type': 'Conspiracy', 'bias': 'left'},
    'zerohedge.com': {'score': -26, 'type': 'Financial Conspiracy', 'bias': 'right'},
    'beforeitsnews.com': {'score': -32, 'type': 'Conspiracy', 'bias': 'varies'},
    'worldnetdaily.com': {'score': -29, 'type': 'Political Conspiracy', 'bias': 'right'},
    'prisonplanet.com': {'score': -34, 'type': 'Conspiracy', 'bias': 'right'},
    'activistpost.com': {'score': -27, 'type': 'Conspiracy', 'bias': 'varies'},
    'rt.com': {'score': -25, 'type': 'State Media', 'bias': 'varies'},
    'sputniknews.com': {'score': -28, 'type': 'State Media', 'bias': 'varies'},
    
    # Indian Fake News/Misinformation Sites
    'postcard.news': {'score': -38, 'type': 'Fake News', 'bias': 'right'},
    'indiasamvad.co.in': {'score': -35, 'type': 'Fake News', 'bias': 'right'},
    'newsnation.in': {'score': -25, 'type': 'Unreliable', 'bias': 'right'},
    'pgurus.com': {'score': -30, 'type': 'Conspiracy', 'bias': 'right'},
    'truescoop.news': {'score': -32, 'type': 'Fake News', 'bias': 'varies'},
    'rightlog.in': {'score': -29, 'type': 'Political Blog', 'bias': 'right'},
    'kreately.in': {'score': -26, 'type': 'Fake News', 'bias': 'right'},
    
    # Tier 9 - Extreme Misinformation/Satire (-40+ points)
    'theonion.com': {'score': -45, 'type': 'News Satire', 'bias': 'varies'},
    'thefauxy.com': {'score': -55, 'type': 'News Satire', 'bias': 'varies'},  # More aggressive penalty
    'fakingnews.firstpost.com': {'score': -48, 'type': 'News Satire', 'bias': 'varies'},
    'nationalreport.net': {'score': -42, 'type': 'Fake News', 'bias': 'varies'},
    'worldnewsdailyreport.com': {'score': -44, 'type': 'Fake News', 'bias': 'varies'},
    'empirenews.net': {'score': -46, 'type': 'Fake News', 'bias': 'varies'},
    'newsthump.com': {'score': -43, 'type': 'News Satire', 'bias': 'varies'},
    'waterfordwhispersnews.com': {'score': -41, 'type': 'News Satire', 'bias': 'varies'},
    'stormfront.org': {'score': -60, 'type': 'Hate Site', 'bias': 'right'},
    'dailystormer.name': {'score': -65, 'type': 'Hate Site', 'bias': 'right'}
}

# Real-time web scraping endpoints for fact-checkers
FACT_CHECKER_ENDPOINTS = {
    'snopes': {
        'search_url': 'https://www.snopes.com/api/v1/snopes/search',
        'base_url': 'https://www.snopes.com',
        'verdict_selectors': ['.rating-wrapper .rating', '.claim-text']
    },
    'politifact': {
        'search_url': 'https://www.politifact.com/factchecks/',
        'base_url': 'https://www.politifact.com',
        'verdict_selectors': ['.truth-o-meter', '.statement__text']
    },
    'factcheck': {
        'search_url': 'https://www.factcheck.org',
        'base_url': 'https://www.factcheck.org',
        'verdict_selectors': ['.entry-content', '.post-title']
    }
}

# Advanced ML models for real-time analysis
ML_MODELS = {
    'tfidf_vectorizer': None,
    'fake_news_classifier': None,
    'bias_detector': None,
    'sentiment_analyzer': None
}

# Enhanced fake news detection patterns
FAKE_NEWS_INDICATORS = {
    'emotional_manipulation': [
        r'\b(shocking|unbelievable|incredible|mind-blowing|devastating|horrifying)\b',
        r'\b(must see|won\'t believe|will shock you|doctors hate|exposed)\b',
        r'\b(secret|hidden truth|they don\'t want you to know|coverup)\b',
        r'\b(urgent|breaking|alert|warning|crisis)\b'
    ],
    'clickbait_patterns': [
        r'\b\d+\s+(reasons|ways|things|facts|secrets|tricks)\b',
        r'\byou won\'t believe\b',
        r'\bwhat happened next\b',
        r'\bthis will change everything\b',
        r'\b(number \d+ will shock you|wait until you see)\b'
    ],
    'conspiracy_language': [
        r'\b(deep state|globalist|agenda|puppet|wake up|sheeple)\b',
        r'\b(false flag|crisis actor|staged|hoax|psyop)\b',
        r'\b(mainstream media lies|msm|fake news media)\b',
        r'\b(illuminati|new world order|bilderberg)\b'
    ],
    'pseudoscience_indicators': [
        r'\b(big pharma|natural cure|miracle cure|doctors hate)\b',
        r'\b(chemical free|toxin free|detox|cleanse)\b',
        r'\b(suppress|hidden cure|conspiracy|government cover)\b',
        r'\b(alternative medicine|holistic|energy healing)\b'
    ],
    'credibility_boosters': [
        r'\b(peer-reviewed|published in|journal|study|research)\b',
        r'\b(according to experts|scientists say|data shows)\b',
        r'\b(reuters|ap news|associated press|bbc)\b'
    ]
}

# Credibility weights for multi-component scoring
CREDIBILITY_WEIGHTS = {
    'source_credibility': 0.35,    # 35% weight
    'content_quality': 0.25,       # 25% weight  
    'fact_check_matches': 0.20,    # 20% weight
    'ml_prediction': 0.15,         # 15% weight
    'external_verification': 0.05   # 5% weight
}

def initialize_ml_models():
    """Initialize machine learning models for advanced analysis"""
    global ML_MODELS
    try:
        # Initialize TF-IDF vectorizer for text analysis
        ML_MODELS['tfidf_vectorizer'] = TfidfVectorizer(
            max_features=10000,
            stop_words='english',
            ngram_range=(1, 3),
            min_df=2,
            max_df=0.95
        )
        
        # Initialize logistic regression for fake news classification
        ML_MODELS['fake_news_classifier'] = LogisticRegression(
            random_state=42,
            max_iter=1000
        )
        
        logger.info("ML models initialized successfully")
        return True
    except Exception as e:
        logger.error(f"Failed to initialize ML models: {e}")
        return False

def real_time_web_scraping(claims, timeout=10):
    """Perform real-time web scraping of fact-checkers for claim verification"""
    results = []
    if not claims:
        return results
    
    for claim in claims[:3]:  # Limit to top 3 claims for performance
        try:
            # Extract key terms from claim for search
            key_terms = extract_search_terms(claim)
            search_query = ' '.join(key_terms[:5])  # Top 5 keywords
            
            # Search each fact-checker
            for checker_name, config in FACT_CHECKER_ENDPOINTS.items():
                try:
                    scraped_result = scrape_fact_checker(checker_name, search_query, config, timeout)
                    if scraped_result:
                        results.append({
                            'claim': claim,
                            'source': checker_name,
                            'verdict': scraped_result.get('verdict', 'Unknown'),
                            'confidence': scraped_result.get('confidence', 0.5),
                            'url': scraped_result.get('url', ''),
                            'snippet': scraped_result.get('snippet', '')
                        })
                except Exception as e:
                    logger.warning(f"Error scraping {checker_name}: {e}")
                    continue
                    
        except Exception as e:
            logger.error(f"Error processing claim '{claim[:50]}...': {e}")
            continue
    
    return results

def extract_search_terms(claim):
    """Extract important terms from claim for search optimization"""
    if not claim:
        return []
    
    # Remove common stop words and extract meaningful terms
    stop_words = {'the', 'a', 'an', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for', 'of', 'with', 'by', 'is', 'are', 'was', 'were', 'be', 'been', 'have', 'has', 'had', 'do', 'does', 'did', 'will', 'would', 'could', 'should'}
    
    # Extract words, prioritize nouns and named entities
    words = re.findall(r'\b[A-Za-z]+\b', claim.lower())
    filtered_words = [w for w in words if w not in stop_words and len(w) > 2]
    
    # Prioritize capitalized words (likely proper nouns) from original text
    proper_nouns = re.findall(r'\b[A-Z][a-z]+\b', claim)
    
    return proper_nouns + filtered_words[:8]

def scrape_fact_checker(checker_name, query, config, timeout):
    """Scrape individual fact-checker website"""
    try:
        if checker_name == 'snopes':
            return scrape_snopes(query, timeout)
        elif checker_name == 'politifact':
            return scrape_politifact(query, timeout)
        elif checker_name == 'factcheck':
            return scrape_factcheck_org(query, timeout)
        else:
            return None
    except Exception as e:
        logger.error(f"Error scraping {checker_name}: {e}")
        return None

def scrape_snopes(query, timeout=10):
    """Scrape Snopes for fact-check results"""
    try:
        # Use Google site search for better results
        search_url = f"https://www.google.com/search?q=site:snopes.com+{query.replace(' ', '+')}"
        
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        }
        
        response = requests.get(search_url, headers=headers, timeout=timeout)
        if response.status_code != 200:
            return None
            
        soup = BeautifulSoup(response.text, 'html.parser')
        
        # Find Snopes results
        for result in soup.find_all('div', class_='g')[:3]:  # Check top 3 results
            link_elem = result.find('a')
            if not link_elem or 'snopes.com' not in link_elem.get('href', ''):
                continue
                
            title = result.find('h3')
            snippet = result.find('span', class_='st')
            
            if title:
                title_text = title.get_text().lower()
                verdict = 'Unknown'
                confidence = 0.3
                
                # Extract verdict from title/snippet
                if any(word in title_text for word in ['false', 'fake', 'incorrect', 'misleading']):
                    verdict = 'False'
                    confidence = 0.8
                elif any(word in title_text for word in ['true', 'correct', 'accurate']):
                    verdict = 'True'
                    confidence = 0.8
                elif any(word in title_text for word in ['mixed', 'partly', 'unproven']):
                    verdict = 'Mixed'
                    confidence = 0.6
                
                return {
                    'verdict': verdict,
                    'confidence': confidence,
                    'url': link_elem.get('href', ''),
                    'snippet': snippet.get_text() if snippet else title.get_text()
                }
        
        return None
        
    except Exception as e:
        logger.error(f"Error scraping Snopes: {e}")
        return None

def scrape_politifact(query, timeout=10):
    """Scrape PolitiFact for fact-check results"""
    try:
        search_url = f"https://www.google.com/search?q=site:politifact.com+{query.replace(' ', '+')}"
        
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        }
        
        response = requests.get(search_url, headers=headers, timeout=timeout)
        if response.status_code != 200:
            return None
            
        soup = BeautifulSoup(response.text, 'html.parser')
        
        for result in soup.find_all('div', class_='g')[:3]:
            link_elem = result.find('a')
            if not link_elem or 'politifact.com' not in link_elem.get('href', ''):
                continue
                
            title = result.find('h3')
            if title:
                title_text = title.get_text().lower()
                verdict = 'Unknown'
                confidence = 0.3
                
                # PolitiFact Truth-O-Meter ratings
                if any(word in title_text for word in ['pants on fire', 'false', 'mostly false']):
                    verdict = 'False'
                    confidence = 0.9
                elif any(word in title_text for word in ['true', 'mostly true']):
                    verdict = 'True'
                    confidence = 0.8
                elif any(word in title_text for word in ['half-true', 'half true']):
                    verdict = 'Mixed'
                    confidence = 0.7
                
                return {
                    'verdict': verdict,
                    'confidence': confidence,
                    'url': link_elem.get('href', ''),
                    'snippet': title.get_text()
                }
        
        return None
        
    except Exception as e:
        logger.error(f"Error scraping PolitiFact: {e}")
        return None

def scrape_factcheck_org(query, timeout=10):
    """Scrape FactCheck.org for fact-check results"""
    try:
        search_url = f"https://www.google.com/search?q=site:factcheck.org+{query.replace(' ', '+')}"
        
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        }
        
        response = requests.get(search_url, headers=headers, timeout=timeout)
        if response.status_code != 200:
            return None
            
        soup = BeautifulSoup(response.text, 'html.parser')
        
        for result in soup.find_all('div', class_='g')[:3]:
            link_elem = result.find('a')
            if not link_elem or 'factcheck.org' not in link_elem.get('href', ''):
                continue
                
            title = result.find('h3')
            snippet = result.find('span', class_='st')
            
            if title:
                title_text = title.get_text().lower()
                snippet_text = snippet.get_text().lower() if snippet else ''
                
                combined_text = f"{title_text} {snippet_text}"
                verdict = 'Unknown'
                confidence = 0.4
                
                if any(word in combined_text for word in ['false', 'incorrect', 'misleading', 'wrong']):
                    verdict = 'False'
                    confidence = 0.7
                elif any(word in combined_text for word in ['true', 'correct', 'accurate']):
                    verdict = 'True'
                    confidence = 0.7
                elif any(word in combined_text for word in ['misleading', 'lacks context']):
                    verdict = 'Mixed'
                    confidence = 0.6
                
                return {
                    'verdict': verdict,
                    'confidence': confidence,
                    'url': link_elem.get('href', ''),
                    'snippet': snippet.get_text() if snippet else title.get_text()
                }
        
        return None
        
    except Exception as e:
        logger.error(f"Error scraping FactCheck.org: {e}")
        return None

def advanced_claim_extraction(text, title=""):
    """Extract verifiable claims using advanced NLP patterns"""
    if not text:
        return []
    
    claims = []
    text_combined = f"{title} {text}"
    
    # Statistical claims (numbers, percentages)
    stat_pattern = r'(\d+(?:\.\d+)?%?\s*(?:percent|million|billion|thousand|people|cases|deaths|studies|reports?))'
    stat_matches = re.findall(stat_pattern, text_combined, re.IGNORECASE)
    claims.extend([f"Statistical claim: {match}" for match in stat_matches[:5]])
    
    # Quote attribution
    quote_pattern = r'(?:"[^"]{20,100}"),?\s*(?:said|according to|reports|claims)\s+([A-Z][a-z]+\s+[A-Z][a-z]+)'
    quote_matches = re.findall(quote_pattern, text_combined)
    claims.extend([f"Quote by {match[1]}: {match[0][:50]}..." for match in quote_matches[:3]])
    
    # Temporal claims (specific dates/times)
    date_pattern = r'\b(?:in|on|since|during)\s+(\d{4}|(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4})'
    date_matches = re.findall(date_pattern, text_combined, re.IGNORECASE)
    claims.extend([f"Time-based claim: {match}" for match in date_matches[:3]])
    
    # Scientific/medical claims
    science_pattern = r'\b(?:study|research|scientists?|doctors?|experts?)\s+(?:found|discovered|revealed|showed|concluded)\s+([^.]{20,80})'
    science_matches = re.findall(science_pattern, text_combined, re.IGNORECASE)
    claims.extend([f"Scientific claim: {match[:60]}..." for match in science_matches[:3]])
    
    return claims[:8]  # Limit to top 8 claims for performance

def calculate_advanced_trust_score(text, url, title, fact_check_results=None, ml_analysis=None):
    """Calculate comprehensive trust score using multiple weighted factors"""
    try:
        domain = urlparse(url).netloc.lower().replace('www.', '') if url else ''
        
        # Component 1: Source Credibility (35% weight)
        source_score = get_enhanced_source_score(domain)
        source_component = source_score * CREDIBILITY_WEIGHTS['source_credibility']
        
        # Component 2: Content Quality Analysis (25% weight)
        content_score = analyze_advanced_content_quality(text, title)
        content_component = content_score * CREDIBILITY_WEIGHTS['content_quality']
        
        # Component 3: Fact-check Matches (20% weight)
        fact_check_score = analyze_fact_check_results(fact_check_results)
        fact_check_component = fact_check_score * CREDIBILITY_WEIGHTS['fact_check_matches']
        
        # Component 4: ML Prediction (15% weight)
        ml_score = analyze_ml_prediction(ml_analysis)
        ml_component = ml_score * CREDIBILITY_WEIGHTS['ml_prediction']
        
        # Component 5: External Verification (5% weight)
        external_score = analyze_external_signals(url, domain)
        external_component = external_score * CREDIBILITY_WEIGHTS['external_verification']
        
        # Calculate final weighted score
        final_score = (source_component + content_component + fact_check_component + 
                      ml_component + external_component)
        
        # Special handling for satire sites like The Fauxy
        if domain in ['thefauxy.com', 'theonion.com', 'fakingnews.firstpost.com']:
            # Apply additional penalty for satire sites
            final_score -= 25  # Extra penalty
        
        # Normalize to 0-100 scale with aggressive scaling for fake news
        if final_score < -20:  # Strong negative indicators
            normalized_score = max(0, int(20 + final_score * 0.8))  # Aggressive scaling down
        elif final_score > 20:   # Strong positive indicators
            normalized_score = min(100, int(60 + final_score * 1.2))  # Boost good sources
        else:
            normalized_score = max(0, min(100, int(50 + final_score)))
        
        logger.info(f"Trust score breakdown - Source: {source_component:.1f}, "
                   f"Content: {content_component:.1f}, FactCheck: {fact_check_component:.1f}, "
                   f"ML: {ml_component:.1f}, External: {external_component:.1f}, "
                   f"Final: {normalized_score} (domain: {domain})")
        
        return normalized_score
    
    except Exception as e:
        logger.error(f"Error calculating trust score: {e}")
        return 50  # Default neutral score

def get_enhanced_source_score(domain):
    """Get enhanced source credibility score with bias and type information"""
    if not domain:
        return 0
    
    # Check exact domain match
    if domain in ENHANCED_SOURCE_CREDIBILITY:
        return ENHANCED_SOURCE_CREDIBILITY[domain]['score']
    
    # Check subdomain matches
    for source_domain, info in ENHANCED_SOURCE_CREDIBILITY.items():
        if domain.endswith(source_domain) or source_domain in domain:
            return info['score'] * 0.9  # Slightly lower score for subdomains
    
    # Pattern-based scoring for unknown domains
    if any(pattern in domain for pattern in ['news', 'times', 'post', 'herald']):
        return 5  # Slight positive for news-like domains
    elif any(pattern in domain for pattern in ['blog', 'wordpress', 'blogspot']):
        return -8  # Negative for blog platforms
    elif any(pattern in domain for pattern in ['conspiracy', 'truth', 'wake', 'exposed']):
        return -20  # Strong negative for conspiracy-like domains
    elif any(pattern in domain for pattern in ['satire', 'fake', 'onion', 'fauxy']):
        return -35  # Very negative for satire/fake patterns
    
    return 0  # Neutral for unknown domains

def analyze_advanced_content_quality(text, title=""):
    """Analyze content quality using advanced linguistic patterns"""
    if not text:
        return 0
    
    quality_score = 0
    text_combined = f"{title} {text}"
    
    # Professional language indicators (+points)
    professional_patterns = FAKE_NEWS_INDICATORS['credibility_boosters']
    for pattern in professional_patterns:
        matches = len(re.findall(pattern, text_combined, re.IGNORECASE))
        quality_score += min(matches * 4, 12)  # Max 12 points per category
    
    # Check for fake news indicators (-points)
    for category, patterns in FAKE_NEWS_INDICATORS.items():
        if category == 'credibility_boosters':
            continue  # Already processed above
            
        for pattern in patterns:
            matches = len(re.findall(pattern, text_combined, re.IGNORECASE))
            penalty = {
                'emotional_manipulation': -6,
                'clickbait_patterns': -5,
                'conspiracy_language': -10,
                'pseudoscience_indicators': -8
            }.get(category, -4)
            quality_score += matches * penalty
    
    # Grammar and writing quality
    try:
        blob = TextBlob(text[:1500])  # Analyze first 1500 chars
        
        # Sentence structure
        sentences = text.split('.')
        if len(sentences) > 1:
            avg_sentence_length = len(text.split()) / len(sentences)
            if 12 <= avg_sentence_length <= 30:  # Optimal range
                quality_score += 6
            elif avg_sentence_length > 50:  # Too complex/run-on
                quality_score -= 8
        
        # Check for excessive capitalization (shouting)
        caps_ratio = sum(1 for c in text if c.isupper()) / max(len(text), 1)
        if caps_ratio > 0.1:  # More than 10% caps
            quality_score -= min(15, caps_ratio * 100)
        
    except Exception as e:
        logger.warning(f"TextBlob analysis failed: {e}")
    
    return max(-40, min(25, quality_score))  # Extended range

def analyze_fact_check_results(fact_check_results):
    """Analyze real-time fact-checking results to derive credibility score"""
    if not fact_check_results or not isinstance(fact_check_results, list):
        return 0
    
    score = 0
    total_confidence = 0
    
    for result in fact_check_results:
        verdict = result.get('verdict', '').lower()
        confidence = result.get('confidence', 0.5)
        
        if verdict in ['true', 'correct', 'accurate']:
            score += 20 * confidence
        elif verdict in ['false', 'fake', 'incorrect']:
            score -= 30 * confidence  # Stronger penalty
        elif verdict in ['mixed', 'partly', 'half-true']:
            score -= 8 * confidence
        elif verdict in ['misleading', 'unproven']:
            score -= 15 * confidence
        
        total_confidence += confidence
    
    # Bonus/penalty for multiple consistent verdicts
    if len(fact_check_results) >= 2:
        verdicts = [r.get('verdict', '').lower() for r in fact_check_results]
        false_count = sum(1 for v in verdicts if v in ['false', 'fake', 'incorrect'])
        true_count = sum(1 for v in verdicts if v in ['true', 'correct', 'accurate'])
        
        if false_count >= 2:
            score -= 20  # Multiple sources say false
        elif true_count >= 2:
            score += 15  # Multiple sources confirm
    
    # Weight by average confidence
    if total_confidence > 0:
        avg_confidence = total_confidence / len(fact_check_results)
        score *= avg_confidence
    
    return max(-50, min(30, score))

def analyze_ml_prediction(ml_analysis):
    """Analyze machine learning prediction results"""
    if not ml_analysis or not isinstance(ml_analysis, dict):
        return 0
    
    fake_probability = ml_analysis.get('fake_probability', 0.5)
    confidence = ml_analysis.get('confidence', 0.5)
    
    # Convert probability to score (-25 to +25 range)
    base_score = (1 - fake_probability) * 50 - 25
    
    # Adjust by confidence
    adjusted_score = base_score * confidence
    
    return max(-25, min(25, adjusted_score))

def analyze_external_signals(url, domain):
    """Analyze external verification signals"""
    score = 0
    
    # Check for HTTPS (basic security)
    if url and url.startswith('https://'):
        score += 2
    
    # Penalize suspicious TLDs more aggressively
    suspicious_tlds = ['.tk', '.ml', '.ga', '.cf', '.pw', '.top', '.click']
    if any(domain.endswith(tld) for tld in suspicious_tlds):
        score -= 8
    
    # Check for suspicious URL patterns
    if url and any(pattern in url.lower() for pattern in ['bit.ly', 'tinyurl', 'shortened']):
        score -= 5  # Shortened URLs often hide sources
    
    return max(-10, min(5, score))

@app.route('/analyze', methods=['POST'])
def analyze_content():
    """Enhanced analyze endpoint with real-time web scraping and advanced ML"""
    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': 'No data provided'}), 400
        
        text = data.get('text', '').strip()
        url = data.get('url', '')
        title = data.get('title', '')
        domain = data.get('domain', '')
        
        if not text:
            return jsonify({'success': False, 'error': 'No text provided'}), 400
        
        logger.info(f"Analyzing content from {domain} - Length: {len(text)} chars")
        
        # Step 1: Extract claims for fact-checking
        claims = advanced_claim_extraction(text, title)
        logger.info(f"Extracted {len(claims)} claims for verification")
        
        # Step 2: Real-time web scraping for fact-checks
        start_time = time.time()
        fact_check_results = real_time_web_scraping(claims, timeout=8)
        scraping_time = time.time() - start_time
        logger.info(f"Completed web scraping in {scraping_time:.2f}s, found {len(fact_check_results)} results")
        
        # Step 3: Advanced ML analysis (placeholder for now)
        ml_analysis = {
            'fake_probability': 0.5,  # Would be from trained model
            'confidence': 0.7,
            'method': 'heuristic_enhanced'
        }
        
        # Step 4: Calculate comprehensive trust score
        trust_score = calculate_advanced_trust_score(
            text, url, title, fact_check_results, ml_analysis
        )
        
        # Step 5: Detailed analysis
        source_info = ENHANCED_SOURCE_CREDIBILITY.get(domain.replace('www.', ''), {})
        
        # Determine analysis method
        analysis_method = 'hybrid_model_web' if fact_check_results else 'local_comprehensive'
        
        # Generate detailed response
        response = {
            'success': True,
            'data': {
                'trustScore': trust_score,
                'confidence': int(ml_analysis.get('confidence', 0.7) * 100),
                'analysisMethod': analysis_method,
                'source': source_info.get('type', 'Unknown'),
                'sourceBias': source_info.get('bias', 'unknown'),
                'sentiment': analyze_sentiment(text),
                'category': categorize_content(text, url),
                'claimsAnalyzed': len(claims),
                'factChecking': {
                    'results': fact_check_results,
                    'claimsAnalyzed': len(claims),
                    'sources': list(set(r.get('source', 'unknown') for r in fact_check_results))
                },
                'contradictions': identify_content_flags(text, title),
                'details': {
                    'wordCount': len(text.split()),
                    'sourceCredibility': source_info.get('score', 0),
                    'contentQuality': analyze_advanced_content_quality(text, title),
                    'processingTime': f"{scraping_time:.1f}s",
                    'classifier': ml_analysis
                }
            }
        }
        
        logger.info(f"Analysis complete - Trust Score: {trust_score}, Method: {analysis_method}")
        return jsonify(response)
        
    except Exception as e:
        logger.error(f"Error in analyze_content: {e}")
        return jsonify({
            'success': False, 
            'error': f'Analysis failed: {str(e)}'
        }), 500

def analyze_sentiment(text):
    """Analyze sentiment of the text"""
    try:
        if not text:
            return 'neutral'
        blob = TextBlob(text[:1000])  # Analyze first 1000 chars
        polarity = blob.sentiment.polarity
        if polarity > 0.1:
            return 'positive'
        elif polarity < -0.1:
            return 'negative'
        else:
            return 'neutral'
    except:
        return 'neutral'

def categorize_content(text, url):
    """Categorize content type"""
    try:
        text_lower = text.lower() if text else ''
        url_lower = url.lower() if url else ''
        
        if any(word in text_lower for word in ['election', 'vote', 'candidate', 'poll']):
            return 'Politics'
        elif any(word in text_lower for word in ['covid', 'vaccine', 'health', 'medical', 'doctor']):
            return 'Health'
        elif any(word in text_lower for word in ['economy', 'stock', 'market', 'business']):
            return 'Business'
        elif any(word in text_lower for word in ['sports', 'football', 'cricket', 'match']):
            return 'Sports'
        elif any(word in url_lower for word in ['entertainment', 'celebrity', 'movie', 'bollywood']):
            return 'Entertainment'
        else:
            return 'General News'
    except:
        return 'General News'

def identify_content_flags(text, title):
    """Identify potential content issues and contradictions"""
    flags = []
    try:
        combined_text = f"{title} {text}".lower() if text else ""
        
        # Check for emotional manipulation
        emotional_count = sum(len(re.findall(pattern, combined_text, re.IGNORECASE)) 
                            for pattern in FAKE_NEWS_INDICATORS['emotional_manipulation'])
        if emotional_count > 2:
            flags.append("High emotional manipulation detected")
        
        # Check for clickbait
        clickbait_count = sum(len(re.findall(pattern, combined_text, re.IGNORECASE)) 
                            for pattern in FAKE_NEWS_INDICATORS['clickbait_patterns'])
        if clickbait_count > 1:
            flags.append("Clickbait patterns detected")
        
        # Check for conspiracy language
        conspiracy_count = sum(len(re.findall(pattern, combined_text, re.IGNORECASE)) 
                             for pattern in FAKE_NEWS_INDICATORS['conspiracy_language'])
        if conspiracy_count > 1:
            flags.append("Conspiracy language detected")
        
        # Check for pseudoscience
        pseudo_count = sum(len(re.findall(pattern, combined_text, re.IGNORECASE)) 
                         for pattern in FAKE_NEWS_INDICATORS['pseudoscience_indicators'])
        if pseudo_count > 1:
            flags.append("Pseudoscience indicators found")
            
    except Exception as e:
        logger.error(f"Error identifying content flags: {e}")
    
    return flags

@app.route('/health', methods=['GET'])
def health_check():
    """Health check endpoint"""
    return jsonify({
        'status': 'healthy',
        'timestamp': datetime.now().isoformat(),
        'ml_models_ready': ML_MODELS['tfidf_vectorizer'] is not None,
        'fact_checkers': len(FACT_CHECKER_ENDPOINTS)
    })

# Initialize ML models on startup
initialize_ml_models()

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)
