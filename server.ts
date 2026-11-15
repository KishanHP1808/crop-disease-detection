import express from 'express';
import fs from 'node:fs/promises';
import path from 'node:path';
import { createServer as createViteServer } from 'vite';
import dotenv from 'dotenv';
import { GoogleGenAI } from '@google/genai';
import type {
  CropRecord,
  CustomDatasetStore,
  DiseaseRecord,
  MarketPriceRecord,
  SoilProfile,
} from './src/types/dataset.ts';
import { slugifyCropId } from './src/utils/datasetParser.ts';

dotenv.config();

const PORT = 3000;
const DATA_DIR = path.resolve(process.cwd(), 'data');
const STORE_PATH = path.join(DATA_DIR, 'custom-datasets.json');

const EMPTY_STORE: CustomDatasetStore = {
  crops: [],
  diseases: [],
  soils: [],
  marketPrices: [],
};

async function readStore(): Promise<CustomDatasetStore> {
  try {
    const raw = await fs.readFile(STORE_PATH, 'utf-8');
    const parsed = JSON.parse(raw);
    return {
      crops: Array.isArray(parsed.crops) ? parsed.crops : [],
      diseases: Array.isArray(parsed.diseases) ? parsed.diseases : [],
      soils: Array.isArray(parsed.soils) ? parsed.soils : [],
      marketPrices: Array.isArray(parsed.marketPrices) ? parsed.marketPrices : [],
    };
  } catch {
    return { ...EMPTY_STORE };
  }
}

async function writeStore(store: CustomDatasetStore): Promise<void> {
  await fs.mkdir(DATA_DIR, { recursive: true });
  await fs.writeFile(STORE_PATH, JSON.stringify(store, null, 2), 'utf-8');
}

async function startServer() {
  const app = express();
  app.use(express.json({ limit: '5mb' }));

  // Read all user-added dataset records
  app.get('/api/datasets', async (_req, res) => {
    try {
      const store = await readStore();
      res.json(store);
    } catch (err) {
      res.status(500).json({
        error: err instanceof Error ? err.message : 'Failed to load custom datasets.',
      });
    }
  });

  // Bulk import crops (parsed from CSV, JSON, or Markdown table)
  app.post('/api/datasets/crops/bulk', async (req, res) => {
    try {
      const items = Array.isArray(req.body?.records) ? req.body.records : [];
      if (items.length === 0) {
        res.status(400).json({ error: 'No crop records provided in request body.' });
        return;
      }

      const store = await readStore();
      const now = new Date().toISOString();
      const map = new Map<string, CropRecord>();
      for (const existing of store.crops) {
        map.set(existing.id, existing);
      }

      const imported: CropRecord[] = [];
      for (const item of items) {
        const name = typeof item?.name === 'string' ? item.name.trim() : '';
        if (!name) continue;
        const id = slugifyCropId(name);
        const record: CropRecord = {
          id,
          name,
          scientificName: typeof item.scientificName === 'string' ? item.scientificName.trim() || undefined : undefined,
          category: typeof item.category === 'string' && item.category.trim() ? item.category.trim() : 'Custom Import',
          majorStates: Array.isArray(item.majorStates) && item.majorStates.length > 0
            ? item.majorStates.map((s: unknown) => String(s).trim()).filter(Boolean)
            : ['All India'],
          season: typeof item.season === 'string' ? item.season.trim() || undefined : undefined,
          soilAndClimate: typeof item.soilAndClimate === 'string' ? item.soilAndClimate.trim() || undefined : undefined,
          mainUses: typeof item.mainUses === 'string' ? item.mainUses.trim() || undefined : undefined,
          description: typeof item.description === 'string' ? item.description.trim() || undefined : undefined,
          source: 'custom',
          createdAt: now,
        };
        map.set(id, record);
        imported.push(record);
      }

      if (imported.length === 0) {
        res.status(400).json({ error: 'No valid crop rows with a non-empty name were found.' });
        return;
      }

      store.crops = Array.from(map.values());
      await writeStore(store);
      res.status(201).json({ importedCount: imported.length, crops: store.crops });
    } catch (err) {
      res.status(500).json({
        error: err instanceof Error ? err.message : 'Failed to save bulk crop dataset.',
      });
    }
  });

  // Add a single custom crop record
  app.post('/api/datasets/crops', async (req, res) => {
    try {
      const body = req.body ?? {};
      const name = typeof body.name === 'string' ? body.name.trim() : '';
      const category = typeof body.category === 'string' ? body.category.trim() : '';
      const statesRaw = Array.isArray(body.majorStates)
        ? body.majorStates
        : typeof body.majorStates === 'string'
          ? body.majorStates.split(',').map((s: string) => s.trim()).filter(Boolean)
          : [];

      if (!name || !category || statesRaw.length === 0) {
        res.status(400).json({
          error: 'Crop name, category, and at least one growing state are required.',
        });
        return;
      }

      const store = await readStore();
      const id = slugifyCropId(name);
      const newCrop: CropRecord = {
        id,
        name,
        scientificName: typeof body.scientificName === 'string' ? body.scientificName.trim() || undefined : undefined,
        category,
        majorStates: statesRaw,
        season: typeof body.season === 'string' ? body.season.trim() || undefined : undefined,
        soilAndClimate: typeof body.soilAndClimate === 'string' ? body.soilAndClimate.trim() || undefined : undefined,
        mainUses: typeof body.mainUses === 'string' ? body.mainUses.trim() || undefined : undefined,
        description: typeof body.description === 'string' ? body.description.trim() || undefined : undefined,
        source: 'custom',
        createdAt: new Date().toISOString(),
      };

      const filtered = store.crops.filter((c) => c.id !== id);
      store.crops = [newCrop, ...filtered];
      await writeStore(store);
      res.status(201).json({ crop: newCrop, crops: store.crops });
    } catch (err) {
      res.status(500).json({
        error: err instanceof Error ? err.message : 'Failed to save crop record.',
      });
    }
  });

  // Delete a custom crop record
  app.delete('/api/datasets/crops/:id', async (req, res) => {
    try {
      const { id } = req.params;
      const store = await readStore();
      const before = store.crops.length;
      store.crops = store.crops.filter((c) => c.id !== id);
      if (store.crops.length === before) {
        res.status(404).json({ error: 'Custom crop record not found.' });
        return;
      }
      await writeStore(store);
      res.json({ deletedId: id, crops: store.crops });
    } catch (err) {
      res.status(500).json({
        error: err instanceof Error ? err.message : 'Failed to delete crop record.',
      });
    }
  });

  // Add a custom disease record
  app.post('/api/datasets/diseases', async (req, res) => {
    try {
      const body = req.body ?? {};
      const cropName = typeof body.cropName === 'string' ? body.cropName.trim() : '';
      const name = typeof body.name === 'string' ? body.name.trim() : '';
      const symptoms = typeof body.symptoms === 'string' ? body.symptoms.trim() : '';
      if (!cropName || !name || !symptoms) {
        res.status(400).json({
          error: 'Crop name, disease name, and symptoms are required.',
        });
        return;
      }

      const store = await readStore();
      const id = slugifyCropId(`${cropName}-${name}`);
      const record: DiseaseRecord = {
        id,
        cropName,
        name,
        scientificName: typeof body.scientificName === 'string' ? body.scientificName.trim() : 'Unspecified pathogen',
        symptoms,
        causes: typeof body.causes === 'string' ? body.causes.trim() : 'Environmental stress or pathogen infection',
        organicTreatment: typeof body.organicTreatment === 'string' ? body.organicTreatment.trim() : 'Apply neem-based bio-control and field sanitation.',
        chemicalTreatment: typeof body.chemicalTreatment === 'string' ? body.chemicalTreatment.trim() : 'Consult local KVK agronomist for targeted fungicide/bactericide.',
        requiredPesticide: typeof body.requiredPesticide === 'string' ? body.requiredPesticide.trim() : 'Standard broad-spectrum protectant',
        requiredFertilizer: typeof body.requiredFertilizer === 'string' ? body.requiredFertilizer.trim() : 'Balanced NPK + micronutrients',
        recoveryDays: Number(body.recoveryDays) > 0 ? Number(body.recoveryDays) : 10,
        source: 'custom',
      };

      store.diseases = [record, ...store.diseases.filter((d) => d.id !== id)];
      await writeStore(store);
      res.status(201).json({ disease: record, diseases: store.diseases });
    } catch (err) {
      res.status(500).json({
        error: err instanceof Error ? err.message : 'Failed to save disease record.',
      });
    }
  });

  // Delete a custom disease record
  app.delete('/api/datasets/diseases/:id', async (req, res) => {
    try {
      const { id } = req.params;
      const store = await readStore();
      store.diseases = store.diseases.filter((d) => d.id !== id);
      await writeStore(store);
      res.json({ deletedId: id, diseases: store.diseases });
    } catch (err) {
      res.status(500).json({
        error: err instanceof Error ? err.message : 'Failed to delete disease record.',
      });
    }
  });

  // Add a custom soil profile
  app.post('/api/datasets/soils', async (req, res) => {
    try {
      const body = req.body ?? {};
      const locationName = typeof body.locationName === 'string' ? body.locationName.trim() : '';
      const soilType = typeof body.soilType === 'string' ? body.soilType.trim() : '';
      if (!locationName || !soilType) {
        res.status(400).json({ error: 'Location name and soil type are required.' });
        return;
      }

      const store = await readStore();
      const id = slugifyCropId(`${locationName}-${soilType}`);
      const record: SoilProfile = {
        id,
        locationName,
        soilType,
        phLevel: Number(body.phLevel) || 6.8,
        organicCarbonPct: Number(body.organicCarbonPct) || 0.7,
        nitrogenLevel: typeof body.nitrogenLevel === 'string' && body.nitrogenLevel.trim() ? body.nitrogenLevel.trim() : 'Medium',
        phosphorusLevel: typeof body.phosphorusLevel === 'string' && body.phosphorusLevel.trim() ? body.phosphorusLevel.trim() : 'Medium',
        potassiumLevel: typeof body.potassiumLevel === 'string' && body.potassiumLevel.trim() ? body.potassiumLevel.trim() : 'Medium',
        drainageQuality: typeof body.drainageQuality === 'string' && body.drainageQuality.trim() ? body.drainageQuality.trim() : 'Well-Drained',
        commonSoilDiseases: typeof body.commonSoilDiseases === 'string' && body.commonSoilDiseases.trim() ? body.commonSoilDiseases.trim() : 'Root Rot, Wilt',
        source: 'custom',
      };

      store.soils = [record, ...store.soils.filter((s) => s.id !== id)];
      await writeStore(store);
      res.status(201).json({ soil: record, soils: store.soils });
    } catch (err) {
      res.status(500).json({
        error: err instanceof Error ? err.message : 'Failed to save soil profile.',
      });
    }
  });

  // Add a custom APMC market price record
  app.post('/api/datasets/market', async (req, res) => {
    try {
      const body = req.body ?? {};
      const cropName = typeof body.cropName === 'string' ? body.cropName.trim() : '';
      const marketName = typeof body.marketName === 'string' ? body.marketName.trim() : '';
      const state = typeof body.state === 'string' ? body.state.trim() : '';
      const pricePerQuintal = Number(body.pricePerQuintal);
      if (!cropName || !marketName || !state || !Number.isFinite(pricePerQuintal) || pricePerQuintal <= 0) {
        res.status(400).json({ error: 'Crop name, market name, state, and positive price per quintal are required.' });
        return;
      }

      const prevPrice = Number(body.prevPrice) > 0 ? Number(body.prevPrice) : pricePerQuintal;
      const priceChangePct = Number((((pricePerQuintal - prevPrice) / prevPrice) * 100).toFixed(2));
      const store = await readStore();
      const id = slugifyCropId(`${marketName}-${cropName}`);
      const record: MarketPriceRecord = {
        id,
        cropName,
        marketName,
        state,
        pricePerQuintal,
        prevPrice,
        priceChangePct,
        demandLevel: body.demandLevel === 'LOW' || body.demandLevel === 'MEDIUM' ? body.demandLevel : 'HIGH',
        bestSellDay: typeof body.bestSellDay === 'string' && body.bestSellDay.trim() ? body.bestSellDay.trim() : 'Thursday',
        source: 'custom',
      };

      store.marketPrices = [record, ...store.marketPrices.filter((m) => m.id !== id)];
      await writeStore(store);
      res.status(201).json({ marketPrice: record, marketPrices: store.marketPrices });
    } catch (err) {
      res.status(500).json({
        error: err instanceof Error ? err.message : 'Failed to save market price record.',
      });
    }
  });

  // Optional Gemini-assisted agronomic symptom / dataset enrichment helper
  app.post('/api/diagnostics/analyze', async (req, res) => {
    const apiKey = process.env.GEMINI_API_KEY;
    if (!apiKey || apiKey === 'MY_GEMINI_API_KEY') {
      res.status(503).json({
        error: 'GEMINI_API_KEY is not configured in Secrets. Configure it in Settings > Secrets to run AI symptom analysis.',
      });
      return;
    }

    const cropName = typeof req.body?.cropName === 'string' ? req.body.cropName.trim() : '';
    const symptoms = typeof req.body?.symptoms === 'string' ? req.body.symptoms.trim() : '';
    if (!cropName || !symptoms) {
      res.status(400).json({ error: 'Provide both a crop name and observed symptoms.' });
      return;
    }

    try {
      const ai = new GoogleGenAI({
        apiKey,
        httpOptions: {
          headers: {
            'User-Agent': 'aistudio-build',
          },
        },
      });

      const response = await ai.models.generateContent({
        model: 'gemini-4-hydrogen',
        contents: `Crop: ${cropName}\nObserved symptoms or query: ${symptoms}\nProvide a concise agronomic summary covering likely condition/pathogen, organic management, chemical control (with Indian standard dosages if relevant), and soil/climate factors.`,
        config: {
          systemInstruction:
            'You are an ICAR-aligned Indian agricultural pathologist and dataset curator. Keep recommendations concise, factual, and structured in plain readable text.',
        },
      });

      res.json({ analysis: response.text ?? 'No analysis returned.' });
    } catch (err) {
      res.status(500).json({
        error: err instanceof Error ? err.message : 'Failed to run Gemini diagnostic analysis.',
      });
    }
  });

  // Google Maps client configuration endpoint (reads runtime secret without hardcoding)
  app.get('/api/maps/config', (_req, res) => {
    const apiKey =
      process.env.VITE_GOOGLE_MAPS_API_KEY ||
      process.env.GOOGLE_MAPS_API_KEY ||
      '';
    res.json({ apiKey });
  });

  // Gemini 4 Hydrogen + Google Maps Grounding endpoint (server-side only)
  app.post('/api/maps/grounding', async (req, res) => {
    const apiKey = process.env.GEMINI_API_KEY;
    if (!apiKey || apiKey === 'MY_GEMINI_API_KEY') {
      res.status(503).json({
        error: 'GEMINI_API_KEY is not configured in Secrets. Configure it in Settings > Secrets to run Maps-grounded queries.',
      });
      return;
    }

    const queryText = typeof req.body?.query === 'string' ? req.body.query.trim() : '';
    if (!queryText) {
      res.status(400).json({ error: 'Provide a regional agricultural query to search with Google Maps grounding.' });
      return;
    }

    const latitude = Number(req.body?.latitude);
    const longitude = Number(req.body?.longitude);
    const hasCoords =
      Number.isFinite(latitude) &&
      Number.isFinite(longitude) &&
      latitude >= -90 &&
      latitude <= 90 &&
      longitude >= -180 &&
      longitude <= 180;

    const cropContext = typeof req.body?.cropContext === 'string' ? req.body.cropContext.trim() : '';
    const prompt = cropContext
      ? `Regional Indian agricultural context (${cropContext}): ${queryText}`
      : `Indian agricultural regional inquiry: ${queryText}`;

    try {
      const ai = new GoogleGenAI({
        apiKey,
        httpOptions: {
          headers: {
            'User-Agent': 'aistudio-build',
          },
        },
      });

      const response = await ai.models.generateContent({
        model: 'gemini-4-hydrogen',
        contents: prompt,
        config: {
          tools: [{ googleMaps: {} }],
          ...(hasCoords
            ? {
                toolConfig: {
                  retrievalConfig: {
                    latLng: { latitude, longitude },
                  },
                },
              }
            : {}),
        },
      });

      const rawChunks = response.candidates?.[0]?.groundingMetadata?.groundingChunks ?? [];
      const sources: Array<{ title: string; uri: string; reviewSnippets?: string[] }> = [];
      const seenUris = new Set<string>();

      for (const chunk of rawChunks) {
        const mapsInfo = (chunk as {
          maps?: {
            uri?: string;
            title?: string;
            placeAnswerSources?: { reviewSnippets?: unknown[] };
          };
        }).maps;

        if (!mapsInfo?.uri || seenUris.has(mapsInfo.uri)) continue;
        seenUris.add(mapsInfo.uri);

        const snippets: string[] = [];
        const rawSnippets = mapsInfo.placeAnswerSources?.reviewSnippets;
        if (Array.isArray(rawSnippets)) {
          for (const item of rawSnippets) {
            if (typeof item === 'string' && item.trim()) {
              snippets.push(item.trim());
            } else if (item && typeof item === 'object') {
              const snippetObj = item as { text?: string; review?: string };
              const val = snippetObj.text || snippetObj.review;
              if (typeof val === 'string' && val.trim()) snippets.push(val.trim());
            }
          }
        }

        sources.push({
          title: mapsInfo.title || 'Google Maps Place',
          uri: mapsInfo.uri,
          ...(snippets.length > 0 ? { reviewSnippets: snippets } : {}),
        });
      }

      res.json({
        answer: response.text ?? 'No grounded response returned.',
        sources,
        ...(hasCoords ? { latLng: { latitude, longitude } } : {}),
      });
    } catch (err) {
      const rawMessage = err instanceof Error ? err.message : 'Failed to run Maps-grounded query.';
      let friendlyMessage = rawMessage;
      try {
        const parsed = JSON.parse(rawMessage) as { error?: { message?: string; status?: string } };
        if (parsed?.error?.message) {
          friendlyMessage = parsed.error.message;
        }
      } catch {
        // Keep raw message if not JSON
      }
      const isRateLimit =
        rawMessage.includes('RESOURCE_EXHAUSTED') || rawMessage.includes('429');
      const status = isRateLimit ? 429 : 500;
      res.status(status).json({
        error: isRateLimit
          ? 'Gemini API quota or rate limit reached for Maps grounding. Please try again shortly or use the Places API (New) search above.'
          : friendlyMessage,
      });
    }
  });

  if (process.env.NODE_ENV !== 'production') {
    const vite = await createViteServer({
      server: { middlewareMode: true },
      appType: 'spa',
    });
    app.use(vite.middlewares);
  } else {
    const distPath = path.resolve(process.cwd(), 'dist');
    app.use(express.static(distPath));
    app.get('*', (_req, res) => {
      res.sendFile(path.join(distPath, 'index.html'));
    });
  }

  app.listen(PORT, '0.0.0.0', () => {
    console.log(`AgriGuard Dataset Studio listening on http://localhost:${PORT}`);
  });
}

startServer();
