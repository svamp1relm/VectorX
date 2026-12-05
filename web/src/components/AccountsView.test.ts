import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { CapitalAccount, CapitalConnection, CapitalDashboard, CapitalPosition } from '../types'

const listCapitalAccounts = vi.fn()
const createCapitalAccount = vi.fn()
const archiveCapitalAccount = vi.fn()
const listCapitalPositions = vi.fn()
const addCapitalPosition = vi.fn()
const correctCapitalPosition = vi.fn()
const getCapitalPositionHistory = vi.fn()
const createCapitalImport = vi.fn()
const confirmCapitalImport = vi.fn()
const getCapitalDashboard = vi.fn()
const listCapitalConnections = vi.fn()
const connectCapitalAccount = vi.fn()
const syncCapitalConnection = vi.fn()
const revokeCapitalConnection = vi.fn()
const checkCapitalPosition = vi.fn()
const listCapitalReconciliations = vi.fn()
const resolveCapitalReconciliation = vi.fn()

vi.mock('../api', () => ({
  listCapitalAccounts: (...args: unknown[]) => listCapitalAccounts(...args),
  createCapitalAccount: (...args: unknown[]) => createCapitalAccount(...args),
  archiveCapitalAccount: (...args: unknown[]) => archiveCapitalAccount(...args),
  listCapitalPositions: (...args: unknown[]) => listCapitalPositions(...args),
  addCapitalPosition: (...args: unknown[]) => addCapitalPosition(...args),
  correctCapitalPosition: (...args: unknown[]) => correctCapitalPosition(...args),
  getCapitalPositionHistory: (...args: unknown[]) => getCapitalPositionHistory(...args),
  createCapitalImport: (...args: unknown[]) => createCapitalImport(...args),
  confirmCapitalImport: (...args: unknown[]) => confirmCapitalImport(...args),
  getCapitalDashboard: (...args: unknown[]) => getCapitalDashboard(...args),
  listCapitalConnections: (...args: unknown[]) => listCapitalConnections(...args),
  connectCapitalAccount: (...args: unknown[]) => connectCapitalAccount(...args),
  syncCapitalConnection: (...args: unknown[]) => syncCapitalConnection(...args),
  revokeCapitalConnection: (...args: unknown[]) => revokeCapitalConnection(...args),
  checkCapitalPosition: (...args: unknown[]) => checkCapitalPosition(...args),
  listCapitalReconciliations: (...args: unknown[]) => listCapitalReconciliations(...args),
  resolveCapitalReconciliation: (...args: unknown[]) => resolveCapitalReconciliation(...args),
}))

const { default: AccountsView } = await import('./AccountsView.vue')

function makeDashboard(overrides: Partial<CapitalDashboard> = {}): CapitalDashboard {
  return {
    target_currency: 'RUB',
    as_of: '2026-01-20',
    total: '10000.000000',
    complete: true,
    accounts: [],
    shares_by_asset_kind: [],
    shares_by_organization: [],
    movements: [],
    completeness: {
      positions_total: 0,
      positions_valued: 0,
      price_unknown: 0,
      fx_unknown: 0,
      drafts: 0,
      unsupported: 0,
      stale_prices: 0,
      archived_accounts: 0,
      unconnected_accounts: 0,
    },
    ...overrides,
  }
}

function makeConnection(overrides: Partial<CapitalConnection> = {}): CapitalConnection {
  return {
    id: 3,
    account_id: 1,
    provider: 'demo-broker',
    status: 'active',
    scopes: ['positions:read'],
    last_synced_at: null,
    last_error: null,
    created_at: '2026-01-20T12:00:00+00:00',
    revoked_at: null,
    ...overrides,
  }
}

function makeAccount(overrides: Partial<CapitalAccount> = {}): CapitalAccount {
  return {
    id: 1,
    organization: 'Bank',
    kind: 'cash',
    name: 'Main',
    currency: 'RUB',
    status: 'active',
    note: '',
    created_at: '2026-01-20T12:00:00+00:00',
    archived_at: null,
    ...overrides,
  }
}

function makePosition(overrides: Partial<CapitalPosition> = {}): CapitalPosition {
  return {
    id: 7,
    account_id: 1,
    asset_kind: 'currency',
    asset_ref: 'RUB',
    unit: 'currency',
    created_at: '2026-01-20T12:00:00+00:00',
    current: {
      id: 11,
      position_id: 7,
      version: 1,
      supersedes_id: null,
      quantity: '100000.000000000000000000',
      price: null,
      price_currency: null,
      price_as_of: null,
      source_code: 'SRC-010',
      status: 'confirmed',
      note: '',
      created_at: '2026-01-20T12:00:00+00:00',
    },
    ...overrides,
  }
}

describe('AccountsView', () => {
  beforeEach(() => {
    getCapitalDashboard.mockResolvedValue(makeDashboard())
    listCapitalConnections.mockResolvedValue([])
    listCapitalReconciliations.mockResolvedValue([])
  })

  it('loads and lists accounts on mount', async () => {
    listCapitalAccounts.mockResolvedValue([makeAccount()])
    const wrapper = mount(AccountsView)
    await flushPromises()
    expect(listCapitalAccounts).toHaveBeenCalledWith(true)
    expect(wrapper.get('[data-testid="accounts-table"]').text()).toContain('Main')
  })

  it('creates an account via the API', async () => {
    listCapitalAccounts.mockResolvedValue([])
    createCapitalAccount.mockResolvedValue(makeAccount())
    listCapitalPositions.mockResolvedValue([])
    const wrapper = mount(AccountsView)
    await flushPromises()
    await wrapper.get('[data-testid="account-form"] input[required]').setValue('New account')
    await wrapper.get('[data-testid="account-form"]').trigger('submit')
    await flushPromises()
    expect(createCapitalAccount).toHaveBeenCalledWith(
      expect.objectContaining({ kind: 'cash', currency: 'RUB', allow_duplicate: false }),
    )
  })

  it('opens positions of a selected account', async () => {
    listCapitalAccounts.mockResolvedValue([makeAccount()])
    listCapitalPositions.mockResolvedValue([makePosition()])
    const wrapper = mount(AccountsView)
    await flushPromises()
    await wrapper.get('[data-testid="accounts-table"] tbody button').trigger('click')
    await flushPromises()
    expect(listCapitalPositions).toHaveBeenCalledWith(1)
    expect(wrapper.get('[data-testid="positions-table"]').text()).toContain('RUB')
  })

  it('archives only after the explicit confirmation', async () => {
    listCapitalAccounts.mockResolvedValue([makeAccount()])
    archiveCapitalAccount.mockResolvedValue(makeAccount({ status: 'archived' }))
    const wrapper = mount(AccountsView)
    await flushPromises()
    const archiveButton = wrapper
      .findAll('[data-testid="accounts-table"] button')
      .find((button) => button.text() === 'Archive')
    expect(archiveButton).toBeDefined()
    await archiveButton!.trigger('click')
    expect(archiveCapitalAccount).not.toHaveBeenCalled()
    const confirmButton = wrapper
      .findAll('[data-testid="accounts-table"] button')
      .find((button) => button.text() === 'Confirm archiving')
    expect(confirmButton).toBeDefined()
    await confirmButton!.trigger('click')
    await flushPromises()
    expect(archiveCapitalAccount).toHaveBeenCalledWith(1, true)
  })

  it('previews and confirms a CSV import', async () => {
    listCapitalAccounts.mockResolvedValue([makeAccount()])
    listCapitalPositions.mockResolvedValue([])
    createCapitalImport.mockResolvedValue({
      session: {
        id: 5,
        account_id: 1,
        filename: 'stmt.csv',
        format: 'csv',
        content_hash: 'abc',
        mapping: {},
        status: 'preview',
        report: {},
        created_at: '2026-01-20T12:00:00+00:00',
        confirmed_at: null,
      },
      rows: [
        {
          id: 1,
          row_no: 2,
          status: 'valid',
          reason: null,
          payload: { asset_kind: 'currency', asset_ref: 'RUB', unit: 'currency', quantity: '100' },
          position_id: null,
        },
      ],
    })
    confirmCapitalImport.mockResolvedValue({
      session: {
        id: 5,
        account_id: 1,
        filename: 'stmt.csv',
        format: 'csv',
        content_hash: 'abc',
        mapping: {},
        status: 'confirmed',
        report: { total_rows: 1, added: 1, duplicates_skipped: 0, errors_skipped: 0 },
        created_at: '2026-01-20T12:00:00+00:00',
        confirmed_at: '2026-01-20T12:01:00+00:00',
      },
      rows: [],
    })

    const wrapper = mount(AccountsView)
    await flushPromises()
    await wrapper.get('[data-testid="accounts-table"] tbody button').trigger('click')
    await flushPromises()

    const form = wrapper.get('[data-testid="import-form"]')
    await form.get('textarea').setValue('asset_kind,asset_ref,unit,quantity\ncurrency,RUB,currency,100')
    await form.trigger('submit')
    await flushPromises()
    expect(createCapitalImport).toHaveBeenCalledWith(
      expect.objectContaining({ account_id: 1, mapping: {} }),
    )
    expect(wrapper.get('[data-testid="import-preview-table"]').text()).toContain('RUB')

    await wrapper.get('[data-testid="import-confirm-all"]').trigger('click')
    await flushPromises()
    expect(confirmCapitalImport).toHaveBeenCalledWith(5, 'all')
    expect(wrapper.get('[data-testid="import-report"]').text()).toContain('1')
  })

  it('renders the capital dashboard with total, completeness and breakdowns', async () => {
    listCapitalAccounts.mockResolvedValue([makeAccount()])
    getCapitalDashboard.mockResolvedValue(
      makeDashboard({
        accounts: [
          {
            account: makeAccount(),
            share: '1.000000',
            valuation: {
              account_id: 1,
              target_currency: 'RUB',
              as_of: '2026-01-20',
              total: '10000.000000',
              complete: true,
              positions: [],
            },
          },
        ],
        shares_by_asset_kind: [{ key: 'currency', value: '10000.000000', share: '1.000000' }],
        movements: [{ currency: 'RUB', deposits: '5000', withdrawals: '1000', net: '4000' }],
        completeness: {
          positions_total: 2,
          positions_valued: 2,
          price_unknown: 0,
          fx_unknown: 0,
          drafts: 0,
          unsupported: 0,
          stale_prices: 0,
          archived_accounts: 0,
          unconnected_accounts: 1,
        },
      }),
    )
    const wrapper = mount(AccountsView)
    await flushPromises()
    expect(wrapper.get('[data-testid="dashboard-total"]').text()).toContain('10000.000000 RUB')
    expect(wrapper.get('[data-testid="dashboard-completeness"]').text()).toContain('Complete data')
    expect(wrapper.get('[data-testid="dashboard-accounts"]').text()).toContain('100.0%')
    expect(wrapper.get('[data-testid="dashboard-by-kind"]').text()).toContain('Money')
    expect(wrapper.get('[data-testid="dashboard-movements"]').text()).toContain('4000')
  })

  it('shows an em-dash with the reason when the total is unknown', async () => {
    listCapitalAccounts.mockResolvedValue([makeAccount()])
    getCapitalDashboard.mockResolvedValue(
      makeDashboard({
        total: null,
        complete: false,
        completeness: {
          ...makeDashboard().completeness,
          positions_total: 1,
          price_unknown: 1,
        },
      }),
    )
    const wrapper = mount(AccountsView)
    await flushPromises()
    expect(wrapper.get('[data-testid="dashboard-total"]').text()).toContain('—')
    expect(wrapper.get('[data-testid="dashboard-total"]').text()).toContain('unknown')
    expect(wrapper.get('[data-testid="dashboard-completeness"]').text()).toContain('no price: 1')
  })

  it('connects, syncs and revokes a read-only connection', async () => {
    listCapitalAccounts.mockResolvedValue([makeAccount()])
    connectCapitalAccount.mockResolvedValue(makeConnection())
    // первый fetch при mount — пусто; после подключения список уже с записью
    listCapitalConnections.mockResolvedValueOnce([])
    listCapitalConnections.mockResolvedValue([makeConnection()])
    syncCapitalConnection.mockResolvedValue({
      connection_id: 3,
      status: 'active',
      positions_added: 2,
      versions_added: 0,
      positions_unchanged: 0,
    })
    revokeCapitalConnection.mockResolvedValue(makeConnection({ status: 'revoked' }))

    const wrapper = mount(AccountsView)
    await flushPromises()

    const form = wrapper.get('[data-testid="connection-form"]')
    await form.get('select').setValue('1')
    await form.get('input[type="password"]').setValue('demo-ok')
    await form.trigger('submit')
    await flushPromises()
    expect(connectCapitalAccount).toHaveBeenCalledWith(
      expect.objectContaining({
        account_id: 1,
        provider: 'demo-broker',
        token: 'demo-ok',
        scopes: ['balances:read', 'positions:read'],
      }),
    )
    expect(wrapper.get('[data-testid="connections-table"]').text()).toContain('demo-broker')

    const syncButton = wrapper
      .findAll('[data-testid="connections-table"] button')
      .find((button) => button.text() === 'Sync now')
    await syncButton!.trigger('click')
    await flushPromises()
    expect(syncCapitalConnection).toHaveBeenCalledWith(3)

    const revokeButton = wrapper
      .findAll('[data-testid="connections-table"] button')
      .find((button) => button.text() === 'Revoke')
    await revokeButton!.trigger('click')
    expect(revokeCapitalConnection).not.toHaveBeenCalled()
    const confirmButton = wrapper
      .findAll('[data-testid="connections-table"] button')
      .find((button) => button.text() === 'Confirm revoke')
    await confirmButton!.trigger('click')
    await flushPromises()
    expect(revokeCapitalConnection).toHaveBeenCalledWith(3, true)
  })

  it('checks a position against the statement and resolves a mismatch', async () => {
    listCapitalAccounts.mockResolvedValue([makeAccount()])
    listCapitalPositions.mockResolvedValue([makePosition()])
    checkCapitalPosition.mockResolvedValue({
      id: 9,
      account_id: 1,
      position_id: 7,
      expected: '12',
      actual: '100000.000000000000000000',
      status: 'mismatch',
      resolution: null,
      note: '',
      source_code: 'SRC-010',
      created_at: '2026-01-20T12:00:00+00:00',
      resolved_at: null,
    })
    listCapitalReconciliations.mockResolvedValue([
      {
        id: 9,
        account_id: 1,
        position_id: 7,
        expected: '12',
        actual: '100000.000000000000000000',
        status: 'mismatch',
        resolution: null,
        note: '',
        source_code: 'SRC-010',
        created_at: '2026-01-20T12:00:00+00:00',
        resolved_at: null,
      },
    ])
    resolveCapitalReconciliation.mockResolvedValue({})

    const wrapper = mount(AccountsView)
    await flushPromises()
    await wrapper.get('[data-testid="accounts-table"] tbody button').trigger('click')
    await flushPromises()

    const form = wrapper.get('[data-testid="reconciliation-form"]')
    await form.get('select').setValue('7')
    await form.get('input[required][inputmode="decimal"]').setValue('12')
    await form.trigger('submit')
    await flushPromises()
    expect(checkCapitalPosition).toHaveBeenCalledWith(
      1,
      expect.objectContaining({ position_id: 7, expected_quantity: '12' }),
    )
    const table = wrapper.get('[data-testid="reconciliations-table"]')
    expect(table.text()).toContain('Mismatch')

    const applyButton = wrapper
      .findAll('[data-testid="reconciliations-table"] button')
      .find((button) => button.text() === 'Apply statement value')
    expect(applyButton).toBeDefined()
    await applyButton!.trigger('click')
    expect(resolveCapitalReconciliation).not.toHaveBeenCalled()
    await wrapper.get('[data-testid="reconciliation-confirm-statement"]').trigger('click')
    await flushPromises()
    expect(resolveCapitalReconciliation).toHaveBeenCalledWith(9, 'statement', true)
  })
})
