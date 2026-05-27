#!/usr/bin/env node
/**
 * Exchanges a short-lived Meta user token for a 60-day long-lived token,
 * finds the connected Instagram Business Account ID, writes both to .env.
 *
 * Usage:
 *   node scripts/setupInstagram.js --short-token "<paste>"
 *   node scripts/setupInstagram.js --refresh        # refresh existing long-lived
 */

require('dotenv').config();
const fs = require('fs');
const path = require('path');
const axios = require('axios');

const ENV_PATH = path.resolve(__dirname, '..', '.env');
const APP_ID = process.env.META_APP_ID;
const APP_SECRET = process.env.META_APP_SECRET;

function setEnv(key, value) {
  let text = fs.existsSync(ENV_PATH) ? fs.readFileSync(ENV_PATH, 'utf8') : '';
  const re = new RegExp(`^${key}=.*$`, 'm');
  if (re.test(text)) {
    text = text.replace(re, `${key}=${value}`);
  } else {
    if (text && !text.endsWith('\n')) text += '\n';
    text += `${key}=${value}\n`;
  }
  fs.writeFileSync(ENV_PATH, text, 'utf8');
}

async function exchange(shortToken) {
  if (!APP_ID || !APP_SECRET) {
    throw new Error('META_APP_ID and META_APP_SECRET must be set in .env first.');
  }
  const { data } = await axios.get('https://graph.facebook.com/v21.0/oauth/access_token', {
    params: {
      grant_type: 'fb_exchange_token',
      client_id: APP_ID,
      client_secret: APP_SECRET,
      fb_exchange_token: shortToken,
    },
    timeout: 15000,
  });
  return data.access_token;
}

async function findIgUserId(token) {
  const { data } = await axios.get('https://graph.facebook.com/v21.0/me/accounts', {
    params: { fields: 'id,name,instagram_business_account', access_token: token },
    timeout: 15000,
  });
  for (const page of data.data || []) {
    if (page.instagram_business_account) {
      return { igId: page.instagram_business_account.id, pageName: page.name };
    }
  }
  throw new Error('No Facebook Page with a linked Instagram Business account found. '
    + 'Make sure your IG account is set to Business/Creator and linked to an FB Page you manage.');
}

async function main() {
  const args = process.argv.slice(2);
  const shortIdx = args.indexOf('--short-token');
  const refresh = args.includes('--refresh');
  const rawToken = shortIdx !== -1 ? args[shortIdx + 1] : null;
  const shortToken = rawToken ? rawToken.trim().replace(/^[<"']|[>"']$/g, '') : null;

  let longToken;
  if (refresh) {
    const existing = process.env.IG_LONG_LIVED_TOKEN || process.env.INSTAGRAM_ACCESS_TOKEN;
    if (!existing) throw new Error('No existing IG_LONG_LIVED_TOKEN to refresh.');
    longToken = await exchange(existing);
  } else if (shortToken) {
    longToken = await exchange(shortToken);
  } else {
    console.error('Usage: node scripts/setupInstagram.js --short-token "<paste>" | --refresh');
    process.exit(1);
  }

  const { igId, pageName } = await findIgUserId(longToken);
  setEnv('IG_LONG_LIVED_TOKEN', longToken);
  setEnv('IG_USER_ID', igId);
  console.log(`OK — page="${pageName}" IG_USER_ID=${igId} token length=${longToken.length}, written to .env`);
}

main().catch((err) => {
  const msg = err.response?.data?.error?.message || err.message;
  console.error('FAIL:', msg);
  process.exit(1);
});
