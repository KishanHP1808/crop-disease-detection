# AgriGuard Firestore Security Specification

## 1. Data Invariants
1. **Default-Deny Catch-All**: Every path defaults to `allow read, write: if false;`.
2. **Verified Identity**: All read and write operations require `request.auth != null` and `request.auth.token.email_verified == true`.
3. **PII Isolation**: `/users/{userId}` stores email/displayName/photoURL strictly private to `userId` (`allow get` for owner only, `allow list: if false`).
4. **Master Gate Parent Integrity**: Subcollections (`/users/{userId}/crops/{cropId}`, `diseases`, `soils`, `marketPrices`, `savedPlaces`) verify `exists(/databases/$(database)/documents/users/$(userId))` on `create` and enforce `ownerId == request.auth.uid`.
5. **Path & ID Poisoning Protection**: Single-document operations validate `isValidId()` (`^[a-zA-Z0-9_\-]+$`, max 128 chars). List queries enforce `resource.data.ownerId == request.auth.uid` without `get()`/`exists()`.
6. **Immutability & Temporal Integrity**: `createdAt == request.time` on create; `createdAt == existing().createdAt` and `updatedAt == request.time` on update; `ownerId` and `uid` are immutable.
7. **Strict Allowlists & Volumetric Caps**: Every `create` checks `keys().hasAll(...) && keys().hasOnly(...)`; every `update` checks `isValid[Entity](incoming())` + `affectedKeys().hasOnly(...)`; all strings and arrays (`majorStates.size() <= 35`) have strict size caps.

## 2. Adversarial "Dirty Dozen" Payloads (All Must Fail with PERMISSION_DENIED)
1. **Unauthenticated Read/Write**: `request.auth == null` attempting `get` or `create` on `/users/u1/crops/quinoa`.
2. **Unverified Email Spoof**: `request.auth.uid == 'u1'` with `email_verified: false` attempting `create` on `/users/u1`.
3. **Cross-Tenant List Scraping**: Authenticated `u2` executing `list` on `/users/u1/crops` (`resource.data.ownerId != 'u2'`).
4. **User Directory Enumeration**: Authenticated `u1` executing `list` on `/users`.
5. **OwnerId Spoofing on Create**: `u1` creating `/users/u1/crops/quinoa` with `{ ownerId: "u2", ... }`.
6. **Shadow Field Injection ("Ghost Field")**: `u1` creating `/users/u1/crops/quinoa` with extra `isAdmin: true` or `isVerified: true` field.
7. **ID Poisoning (1KB Junk Document ID)**: `u1` creating `/users/u1/crops/${'a'.repeat(500)}`.
8. **Client-Spoofed Timestamp**: `u1` creating `/users/u1/crops/quinoa` with `createdAt` set to a past client date instead of `request.time`.
9. **Immutable Owner Tampering on Update**: `u1` updating `/users/u1/crops/quinoa` with `ownerId: "u2"`.
10. **Value Poisoning on Update**: `u1` updating `/users/u1/crops/quinoa` setting `name` to a 5,000-character string or `123` (non-string).
11. **Unbounded Array Injection**: `u1` creating `/users/u1/crops/quinoa` with 50 items in `majorStates` (`> 35`) or non-string first element `[123]`.
12. **Orphan Subcollection Create**: `u1` creating `/users/u1/crops/quinoa` when parent `/users/u1` does not exist in Firestore.
