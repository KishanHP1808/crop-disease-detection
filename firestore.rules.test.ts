import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {
  BLUEPRINT_LIMITS,
  isValidBlueprintId,
  sanitizeStatesList,
  validateCropPayloadForBlueprint,
} from './src/utils/blueprintValidation';

interface SimAuth {
  uid: string;
  emailVerified: boolean;
}

interface SimContext {
  auth: SimAuth | null;
  parentUserExists: boolean;
  existingOwnerId?: string;
}

function simulateCropCreate(ctx: SimContext, userId: string, docId: string, data: Record<string, unknown>): 'ALLOW' | 'PERMISSION_DENIED' {
  if (!ctx.auth || !ctx.auth.emailVerified || ctx.auth.uid !== userId) return 'PERMISSION_DENIED';
  if (!isValidBlueprintId(userId) || !isValidBlueprintId(docId)) return 'PERMISSION_DENIED';
  const check = validateCropPayloadForBlueprint(data, ctx.auth.uid);
  if (!check.valid) return 'PERMISSION_DENIED';
  if (!data.createdAt || !data.updatedAt) return 'PERMISSION_DENIED';
  if (!ctx.parentUserExists) return 'PERMISSION_DENIED';
  return 'ALLOW';
}

test('firestore.rules file exists with global deny catch-all and zero open rules', () => {
  const rulesText = fs.readFileSync('firestore.rules', 'utf8');
  assert.ok(rulesText.includes("rules_version = '2';"));
  assert.ok(rulesText.includes('match /{document=**} {\n      allow read, write: if false;\n    }'));
  assert.ok(!rulesText.includes('allow read: if true;'));
  assert.ok(!rulesText.includes('allow write: if true;'));
  assert.ok(rulesText.includes('request.auth.token.email_verified == true'));
});

test('Dirty Dozen #1-2: Unauthenticated and unverified writes return PERMISSION_DENIED', () => {
  const validPayload = {
    ownerId: 'user_1',
    name: 'Quinoa',
    category: 'Cereals',
    majorStates: ['Rajasthan'],
    createdAt: 'SERVER_TIME',
    updatedAt: 'SERVER_TIME',
  };
  assert.equal(simulateCropCreate({ auth: null, parentUserExists: true }, 'user_1', 'quinoa', validPayload), 'PERMISSION_DENIED');
  assert.equal(
    simulateCropCreate({ auth: { uid: 'user_1', emailVerified: false }, parentUserExists: true }, 'user_1', 'quinoa', validPayload),
    'PERMISSION_DENIED'
  );
});

test('Dirty Dozen #5-7: OwnerId spoofing, ghost shadow field, and 1KB ID poisoning fail', () => {
  const ctx: SimContext = { auth: { uid: 'user_1', emailVerified: true }, parentUserExists: true };

  // Owner spoofing
  assert.equal(
    simulateCropCreate(ctx, 'user_1', 'quinoa', {
      ownerId: 'user_2',
      name: 'Quinoa',
      category: 'Cereals',
      majorStates: ['Rajasthan'],
      createdAt: 'SERVER_TIME',
      updatedAt: 'SERVER_TIME',
    }),
    'PERMISSION_DENIED'
  );

  // Shadow field injection
  assert.equal(
    simulateCropCreate(ctx, 'user_1', 'quinoa', {
      ownerId: 'user_1',
      name: 'Quinoa',
      category: 'Cereals',
      majorStates: ['Rajasthan'],
      isAdmin: true,
      createdAt: 'SERVER_TIME',
      updatedAt: 'SERVER_TIME',
    }),
    'PERMISSION_DENIED'
  );

  // Junk 500-char ID poisoning
  assert.equal(isValidBlueprintId('a'.repeat(500)), false);
  assert.equal(
    simulateCropCreate(ctx, 'user_1', 'a'.repeat(500), {
      ownerId: 'user_1',
      name: 'Quinoa',
      category: 'Cereals',
      majorStates: ['Rajasthan'],
      createdAt: 'SERVER_TIME',
      updatedAt: 'SERVER_TIME',
    }),
    'PERMISSION_DENIED'
  );
});

test('Dirty Dozen #10-12: Oversized strings, unbounded arrays, and orphan creates fail; valid payload passes', () => {
  const ctx: SimContext = { auth: { uid: 'user_1', emailVerified: true }, parentUserExists: true };

  // Oversized name (> 120 chars)
  assert.equal(
    simulateCropCreate(ctx, 'user_1', 'quinoa', {
      ownerId: 'user_1',
      name: 'X'.repeat(BLUEPRINT_LIMITS.cropNameMaxLength + 1),
      category: 'Cereals',
      majorStates: ['Rajasthan'],
      createdAt: 'SERVER_TIME',
      updatedAt: 'SERVER_TIME',
    }),
    'PERMISSION_DENIED'
  );

  // Unbounded array (> 35 states)
  assert.equal(
    simulateCropCreate(ctx, 'user_1', 'quinoa', {
      ownerId: 'user_1',
      name: 'Quinoa',
      category: 'Cereals',
      majorStates: Array.from({ length: 40 }, (_, i) => `State${i}`),
      createdAt: 'SERVER_TIME',
      updatedAt: 'SERVER_TIME',
    }),
    'PERMISSION_DENIED'
  );

  // Orphan create (parent user profile missing)
  assert.equal(
    simulateCropCreate({ auth: { uid: 'user_1', emailVerified: true }, parentUserExists: false }, 'user_1', 'quinoa', {
      ownerId: 'user_1',
      name: 'Quinoa',
      category: 'Cereals',
      majorStates: sanitizeStatesList(['Rajasthan', 'Gujarat']),
      createdAt: 'SERVER_TIME',
      updatedAt: 'SERVER_TIME',
    }),
    'PERMISSION_DENIED'
  );

  // Valid verified owner create with parent profile present
  assert.equal(
    simulateCropCreate(ctx, 'user_1', 'quinoa', {
      ownerId: 'user_1',
      name: 'Quinoa',
      category: 'Cereals',
      majorStates: sanitizeStatesList(['Rajasthan', 'Gujarat']),
      createdAt: 'SERVER_TIME',
      updatedAt: 'SERVER_TIME',
    }),
    'ALLOW'
  );
});
