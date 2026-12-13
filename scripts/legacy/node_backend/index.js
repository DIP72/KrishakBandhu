const express = require('express');
const cors = require('cors');
const mongoose = require('mongoose');
require('dotenv').config();

const app = express();
const PORT = process.env.PORT || 5000;
const MONGO_URI = process.env.MONGO_URI || 'mongodb://localhost:27017/kisanai';

app.use(cors());
app.use(express.json());

const TODAY = '12 Dec 2026';

// --- Mongoose Schemas ---
const schemeSchema = new mongoose.Schema({
  name: String,
  category: String,
  benefit: String,
  eligibility: String,
  documents: [String],
  source: String,
  lastUpdated: String
});

const mandiPriceSchema = new mongoose.Schema({
  crop: String,
  mandi: String,
  minPrice: String,
  maxPrice: String,
  modalPrice: String,
  source: String,
  date: String
});

const weatherAlertSchema = new mongoose.Schema({
  stateKey: { type: String, unique: true },
  location: String,
  temp: String,
  humidity: String,
  wind: String,
  condition: String,
  alertLevel: String,
  advisory: String,
  source: String,
  lastUpdated: String
});

const Scheme = mongoose.model('Scheme', schemeSchema);
const MandiPrice = mongoose.model('MandiPrice', mandiPriceSchema);
const WeatherAlert = mongoose.model('WeatherAlert', weatherAlertSchema);

// --- Seed Data ---
const SEED_SCHEMES = [
  {
    name: 'PM-KISAN (Pradhan Mantri Kisan Samman Nidhi)',
    category: 'Income Support',
    benefit: '₹6,000 per year in 3 equal installments of ₹2,000 directly to bank account.',
    eligibility: 'All landholding farmer families with cultivable land.',
    documents: ['Aadhaar Card', 'Landholding / RoR (Patta) papers', 'Bank Passbook (Aadhaar-seeded)'],
    source: 'pmkisan.gov.in (Ministry of Agriculture)',
    lastUpdated: TODAY
  },
  {
    name: 'PMFBY (Pradhan Mantri Fasal Bima Yojana)',
    category: 'Crop Insurance',
    benefit: 'Crop insurance against natural calamities, pests, and diseases (2% Kharif, 1.5% Rabi premium).',
    eligibility: 'All farmers including sharecroppers and tenant farmers growing notified crops.',
    documents: ['Aadhaar Card', 'Land Record / Tenancy Agreement', 'Sowing Certificate', 'Bank Account Details'],
    source: 'pmfby.gov.in (Ministry of Agriculture)',
    lastUpdated: TODAY
  },
  {
    name: 'Kisan Credit Card (KCC)',
    category: 'Credit / Loan',
    benefit: 'Short-term crop loans up to ₹3 lakh at subsidized 4% interest rate on timely repayment.',
    eligibility: 'Farmers, tenant farmers, oral lessees, and self-help groups.',
    documents: ['Aadhaar & PAN Card', 'Land Records (RoR)', 'Passport-size Photos', 'Bank Application Form'],
    source: 'myscheme.gov.in / NABARD',
    lastUpdated: TODAY
  },
  {
    name: 'Soil Health Card Scheme',
    category: 'Soil & Fertilizer',
    benefit: 'Free soil testing and crop-wise fertilizer recommendations every 2 years.',
    eligibility: 'All farmers across India.',
    documents: ['Aadhaar Card', 'Land / Plot Number'],
    source: 'soilhealth.dac.gov.in (ICAR / State Agri Dept)',
    lastUpdated: TODAY
  }
];

const SEED_MANDI = [
  { crop: 'Paddy (Common)', mandi: 'Cuttack Mandi, Odisha', minPrice: '₹2,183/qtl', maxPrice: '₹2,300/qtl', modalPrice: '₹2,250/qtl', source: 'Agmarknet / e-NAM', date: TODAY },
  { crop: 'Green Gram (Moong)', mandi: 'Bargarh Mandi, Odisha', minPrice: '₹7,800/qtl', maxPrice: '₹8,558/qtl', modalPrice: '₹8,200/qtl', source: 'Agmarknet / e-NAM', date: TODAY },
  { crop: 'Groundnut', mandi: 'Khurda Mandi, Odisha', minPrice: '₹6,100/qtl', maxPrice: '₹6,783/qtl', modalPrice: '₹6,450/qtl', source: 'Agmarknet / e-NAM', date: TODAY },
  { crop: 'Wheat', mandi: 'Khanna Mandi, Punjab', minPrice: '₹2,275/qtl', maxPrice: '₹2,425/qtl', modalPrice: '₹2,350/qtl', source: 'Agmarknet / e-NAM', date: TODAY },
  { crop: 'Cotton', mandi: 'Nagpur Mandi, Maharashtra', minPrice: '₹6,800/qtl', maxPrice: '₹7,350/qtl', modalPrice: '₹7,100/qtl', source: 'Agmarknet / e-NAM', date: TODAY }
];

const SEED_WEATHER = [
  {
    stateKey: 'odisha',
    location: 'Cuttack / Bhubaneswar, Odisha',
    temp: '29°C',
    humidity: '74%',
    wind: '12 km/h',
    condition: 'Partly Cloudy',
    alertLevel: 'Normal',
    advisory: 'IMD Advisory: Favorable for rabi pulse sowing. Avoid spraying during afternoon winds.',
    source: 'IMD (India Meteorological Department)',
    lastUpdated: TODAY
  },
  {
    stateKey: 'punjab',
    location: 'Ludhiana, Punjab',
    temp: '19°C',
    humidity: '58%',
    wind: '9 km/h',
    condition: 'Clear & Cool',
    alertLevel: 'Normal',
    advisory: 'IMD Advisory: Ideal conditions for wheat tillering. Apply first irrigation 21 days after sowing.',
    source: 'IMD (India Meteorological Department)',
    lastUpdated: TODAY
  },
  {
    stateKey: 'maharashtra',
    location: 'Nagpur, Maharashtra',
    temp: '31°C',
    humidity: '45%',
    wind: '14 km/h',
    condition: 'Sunny & Dry',
    alertLevel: 'Dry Spell Watch',
    advisory: 'IMD Advisory: Conserve soil moisture with mulching; use drip irrigation where available.',
    source: 'IMD (India Meteorological Department)',
    lastUpdated: TODAY
  }
];

async function seedDatabase() {
  if ((await Scheme.countDocuments()) === 0) await Scheme.insertMany(SEED_SCHEMES);
  if ((await MandiPrice.countDocuments()) === 0) await MandiPrice.insertMany(SEED_MANDI);
  if ((await WeatherAlert.countDocuments()) === 0) await WeatherAlert.insertMany(SEED_WEATHER);
}

mongoose
  .connect(MONGO_URI)
  .then(async () => {
    console.log(`Connected to MongoDB at ${MONGO_URI}`);
    await seedDatabase();
  })
  .catch((err) => {
    console.error('MongoDB connection error (falling back to in-memory data):', err.message);
  });

const isDbConnected = () => mongoose.connection.readyState === 1;

// --- Routes ---

app.get('/api/health', (req, res) => {
  res.json({
    status: 'ok',
    version: 'v1',
    mongodb: isDbConnected() ? 'connected' : 'disconnected'
  });
});

app.get('/api/schemes', async (req, res) => {
  if (isDbConnected()) {
    const schemes = await Scheme.find();
    return res.json(schemes);
  }
  res.json(SEED_SCHEMES);
});

app.get('/api/weather', async (req, res) => {
  const key = (req.query.location || 'odisha').toLowerCase();
  if (isDbConnected()) {
    const alert = await WeatherAlert.findOne({ stateKey: key }) || await WeatherAlert.findOne({ stateKey: 'odisha' });
    return res.json(alert);
  }
  res.json(SEED_WEATHER.find((w) => w.stateKey === key) || SEED_WEATHER[0]);
});

app.get('/api/mandi-prices', async (req, res) => {
  const { q } = req.query;
  if (isDbConnected()) {
    const filter = q
      ? { $or: [{ crop: new RegExp(q, 'i') }, { mandi: new RegExp(q, 'i') }] }
      : {};
    const prices = await MandiPrice.find(filter);
    return res.json(prices);
  }
  if (q) {
    const query = q.toLowerCase();
    return res.json(SEED_MANDI.filter((m) => m.crop.toLowerCase().includes(query) || m.mandi.toLowerCase().includes(query)));
  }
  res.json(SEED_MANDI);
});

app.post('/api/assistant', (req, res) => {
  const { message = '', language = 'en-IN' } = req.body;
  const q = message.toLowerCase();

  let reply = '';
  let source = '';
  let unsure = false;

  if (q.includes('scheme') || q.includes('kisan') || q.includes('yojana') || q.includes('योजना') || q.includes('ଯୋଜନା')) {
    source = 'Ministry of Agriculture (pmkisan.gov.in / pmfby.gov.in)';
    if (language.startsWith('hi')) {
      reply = 'पीएम-किसान के तहत ₹6,000 प्रति वर्ष मिलते हैं। इसके लिए आधार कार्ड, भूमि रिकॉर्ड और बैंक पासबुक आवश्यक है। (स्रोत: pmkisan.gov.in)';
    } else if (language.startsWith('or')) {
      reply = 'PM-KISAN ଅଧୀନରେ ବର୍ଷକୁ ₹6,000 ମିଳେ। ଏଥିପାଇଁ ଆଧାର କାର୍ଡ, ଜମି ପଟ୍ଟା ଏବଂ ବ୍ୟାଙ୍କ ପାସବୁକ୍ ଆବଶ୍ୟକ। (ଉତ୍ସ: pmkisan.gov.in)';
    } else {
      reply = 'Under PM-KISAN, eligible farmers receive ₹6,000/year. Required documents: Aadhaar, Land Records (RoR), and Bank Passbook. (Source: pmkisan.gov.in)';
    }
  } else if (q.includes('weather') || q.includes('rain') || q.includes('मौसम') || q.includes('ପାଣିପାଗ')) {
    source = 'IMD (India Meteorological Department)';
    if (language.startsWith('hi')) {
      reply = 'IMD के अनुसार ओडिशा में मौसम आंशिक रूप से बादल छाए रहने और 29°C तापमान का अनुमान है। (स्रोत: IMD)';
    } else if (language.startsWith('or')) {
      reply = 'IMD ଅନୁଯାୟୀ ଓଡ଼ିଶାରେ ଆଂଶିକ ମେଘୁଆ ପାଗ ଏବଂ ତାପମାତ୍ରା 29°C ରହିବ। (ଉତ୍ସ: IMD)';
    } else {
      reply = 'Per IMD, Odisha is partly cloudy at 29°C with normal conditions for rabi sowing. (Source: IMD)';
    }
  } else if (q.includes('price') || q.includes('mandi') || q.includes('भाव') || q.includes('ମଣ୍ଡି')) {
    source = 'Agmarknet / e-NAM';
    if (language.startsWith('hi')) {
      reply = 'Agmarknet के अनुसार कटक मंडी में धान का मोडल भाव ₹2,250/क्विंटल है। (स्रोत: Agmarknet)';
    } else if (language.startsWith('or')) {
      reply = 'Agmarknet ଅନୁଯାୟୀ କଟକ ମଣ୍ଡିରେ ଧାନର ମୂଲ୍ୟ ₹2,250/କ୍ୱିଣ୍ଟାଲ ଅଛି। (ଉତ୍ସ: Agmarknet)';
    } else {
      reply = 'Per Agmarknet, Paddy modal price at Cuttack Mandi is ₹2,250/qtl. Check the Mandi Prices tab for more. (Source: Agmarknet)';
    }
  } else {
    unsure = true;
    source = 'Kisan Call Centre Escalation';
    if (language.startsWith('hi')) {
      reply = 'मैं इस प्रश्न का सत्यापित उत्तर देने के लिए सुनिश्चित नहीं हूँ। गलत सलाह से बचने के लिए कृपया किसान कॉल सेंटर (1800-180-1551) पर कृषि विशेषज्ञ से बात करें।';
    } else if (language.startsWith('or')) {
      reply = 'ଏହି ପ୍ରଶ୍ନର ସଠିକ୍ ଉତ୍ତର ଦେବା ପାଇଁ ମୁଁ ନିଶ୍ଚିତ ନୁହେଁ। ଦୟାକରି କୃଷି ବିଶେଷଜ୍ଞଙ୍କ ସହ କଥା ହେବା ପାଇଁ କିଷାନ କଲ୍ ସେଣ୍ଟର (1800-180-1551) କୁ କଲ୍ କରନ୍ତୁ।';
    } else {
      reply = 'I am not sure about this specific question. To avoid any wrong advice, please tap the Call Kisan Call Centre button (1800-180-1551) to speak with an agriculture expert.';
    }
  }

  res.json({ reply, source, unsure, date: TODAY });
});

app.listen(PORT, () => {
  console.log(`KisanAI v1 Backend running on http://localhost:${PORT}`);
});
