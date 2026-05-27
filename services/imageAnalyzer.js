const { GoogleGenerativeAI } = require('@google/generative-ai');
const axios = require('axios');

const API_KEY = process.env.GEMINI_API_KEY;
const MODEL = process.env.GEMINI_MODEL || 'gemini-2.5-flash';

const PROMPT = `You are an Instagram expert for art and handmade-fashion accounts based in India. Analyze this image and produce:

1. A compelling, emoji-friendly Instagram caption (50-150 characters)
2. 15 highly relevant hashtags (space-separated, each starting with #). Mix global art tags with India-specific tags (handmade, indianart, etc.)
3. Best time to post in IST (e.g., "Tuesday 6-8 PM")
4. Content type recommendation (one of: Reels, Stories, Static, Carousel)
5. Content description (1-2 sentences)

Return ONLY this JSON, no preamble, no markdown fence:
{
  "caption": "...",
  "hashtags": "#a #b #c ...",
  "best_time": "Tuesday 6-8 PM",
  "content_type": "Static",
  "description": "..."
}`;

function extractJson(text) {
  const fenced = text.match(/```(?:json)?\s*([\s\S]*?)```/i);
  const raw = fenced ? fenced[1] : text;
  const start = raw.indexOf('{');
  const end = raw.lastIndexOf('}');
  if (start === -1 || end === -1) throw new Error('No JSON object in Gemini response');
  return JSON.parse(raw.slice(start, end + 1));
}

async function fetchImageAsBase64(imageUrl) {
  const res = await axios.get(imageUrl, { responseType: 'arraybuffer' });
  const mimeType = res.headers['content-type'] || 'image/jpeg';
  const data = Buffer.from(res.data).toString('base64');
  return { mimeType, data };
}

async function analyzeImage(imageUrl) {
  if (!API_KEY) throw new Error('GEMINI_API_KEY not set in .env');

  const genAI = new GoogleGenerativeAI(API_KEY);
  const model = genAI.getGenerativeModel({
    model: MODEL,
    generationConfig: {
      responseMimeType: 'application/json',
      maxOutputTokens: 4096,
      temperature: 0.7,
      thinkingConfig: { thinkingBudget: 0 },
    },
  });

  const image = await fetchImageAsBase64(imageUrl);

  const result = await model.generateContent([
    PROMPT,
    { inlineData: { mimeType: image.mimeType, data: image.data } },
  ]);

  const text = result.response.text();
  if (!text || !text.trim()) {
    console.error('[imageAnalyzer] empty Gemini response. Full response:', JSON.stringify(result.response, null, 2));
    throw new Error('Empty Gemini response (check thinking budget / token limits)');
  }
  const analysis = extractJson(text);

  return {
    caption: analysis.caption,
    hashtags: analysis.hashtags,
    best_time: analysis.best_time,
    content_type: analysis.content_type,
    description: analysis.description,
  };
}

module.exports = { analyzeImage };
