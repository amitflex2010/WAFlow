# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Primary: the super admin** (the platform operator), on `/admin`. Adds businesses, connects their WhatsApp numbers,
  records payments, watches use, failures and health, and checks answer quality. Confirmed 2026-12-20.
- Business owners and staff of small businesses: set up documents and the assistant, and answer customers in the inbox.

Computer and phone matter equally.

## Product Purpose

A multi-tenant platform that answers a business's WhatsApp customers from the documents that business uploads, and hands
a chat to staff when it should. It gives information only: it does not book or sell. Success for the operator is running
several businesses and seeing at a glance which one needs attention.

## Positioning

Each business's assistant answers only from that business's own documents. Businesses are isolated from each other, and
only the operator creates them.

## Operating Context

Screens: sign-in, password and invitation links; the business workspace (profile, plan and usage, WhatsApp connection,
documents, unanswered questions, assistant, model key, team); the inbox and a conversation; `/admin` (tenants with
payments and answer quality, plans, overview, failed jobs, health).

## Capabilities and Constraints

- React 19, TypeScript, Vite; one plain stylesheet and no component library.
- Behaviour, wording that tests rely on, and accessibility names stay unless a change is deliberate and tested.
- Money is in rupees; model use is counted in tokens.
- Customer messages and phone numbers are personal data: never used as sample content.

## Brand Commitments

The name "WAFlow AI". No logo or colours exist; the designer proposes them and the operator sees them before they are
applied everywhere. Not to look like an official WhatsApp or Meta product.

## Evidence on Hand

No testimonials, customers or metrics to show. Do not invent any.

## Product Principles

- What needs attention comes first.
- Plain words; every state says what to do next.
- Irreversible actions ask first and say what will be lost.
- Show counts and codes on platform screens, never customers' messages.

## Accessibility & Inclusion

WCAG 2.2 AA.
