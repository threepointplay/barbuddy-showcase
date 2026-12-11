export interface paths {
  '/api/v1/health': {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    /** Health */
    get: operations['health_api_v1_health_get']
    put?: never
    post?: never
    delete?: never
    options?: never
    head?: never
    patch?: never
    trace?: never
  }
  '/api/v1/state': {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    /** Operational State */
    get: operations['operational_state_api_v1_state_get']
    put?: never
    post?: never
    delete?: never
    options?: never
    head?: never
    patch?: never
    trace?: never
  }
  '/api/v1/catalog': {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    /** Catalog */
    get: operations['catalog_api_v1_catalog_get']
    put?: never
    post?: never
    delete?: never
    options?: never
    head?: never
    patch?: never
    trace?: never
  }
  '/api/v1/tickets': {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    /** Tickets */
    get: operations['tickets_api_v1_tickets_get']
    put?: never
    /** Intake */
    post: operations['intake_api_v1_tickets_post']
    delete?: never
    options?: never
    head?: never
    patch?: never
    trace?: never
  }
  '/api/v1/tickets/{ticket_id}': {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    /** Ticket */
    get: operations['ticket_api_v1_tickets__ticket_id__get']
    put?: never
    post?: never
    delete?: never
    options?: never
    head?: never
    patch?: never
    trace?: never
  }
  '/api/v1/bartenders': {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    /** Bartenders */
    get: operations['bartenders_api_v1_bartenders_get']
    put?: never
    post?: never
    delete?: never
    options?: never
    head?: never
    patch?: never
    trace?: never
  }
  '/api/v1/bartenders/{bartender_id}/clock-in': {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    get?: never
    put?: never
    /** Clock In */
    post: operations['clock_in_api_v1_bartenders__bartender_id__clock_in_post']
    delete?: never
    options?: never
    head?: never
    patch?: never
    trace?: never
  }
  '/api/v1/bartenders/{bartender_id}/clock-out': {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    get?: never
    put?: never
    /** Clock Out */
    post: operations['clock_out_api_v1_bartenders__bartender_id__clock_out_post']
    delete?: never
    options?: never
    head?: never
    patch?: never
    trace?: never
  }
  '/api/v1/bartenders/{bartender_id}/instruction': {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    /** Current Instruction */
    get: operations['current_instruction_api_v1_bartenders__bartender_id__instruction_get']
    put?: never
    post?: never
    delete?: never
    options?: never
    head?: never
    patch?: never
    trace?: never
  }
  '/api/v1/bartenders/{bartender_id}/instructions/{instruction_id}/done': {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    get?: never
    put?: never
    /** Done */
    post: operations['done_api_v1_bartenders__bartender_id__instructions__instruction_id__done_post']
    delete?: never
    options?: never
    head?: never
    patch?: never
    trace?: never
  }
  '/api/v1/bartenders/{bartender_id}/instructions/{instruction_id}/skip': {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    get?: never
    put?: never
    /** Skip */
    post: operations['skip_api_v1_bartenders__bartender_id__instructions__instruction_id__skip_post']
    delete?: never
    options?: never
    head?: never
    patch?: never
    trace?: never
  }
  '/api/v1/pickup': {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    /** Ready For Pickup */
    get: operations['ready_for_pickup_api_v1_pickup_get']
    put?: never
    post?: never
    delete?: never
    options?: never
    head?: never
    patch?: never
    trace?: never
  }
  '/api/v1/tickets/{ticket_id}/collect': {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    get?: never
    put?: never
    /** Collect */
    post: operations['collect_api_v1_tickets__ticket_id__collect_post']
    delete?: never
    options?: never
    head?: never
    patch?: never
    trace?: never
  }
  '/api/v1/zones': {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    /** Zones */
    get: operations['zones_api_v1_zones_get']
    put?: never
    post?: never
    delete?: never
    options?: never
    head?: never
    patch?: never
    trace?: never
  }
  '/api/v1/zones/{zone_id}/reserve/{ticket_id}': {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    get?: never
    put?: never
    /** Reserve Zone */
    post: operations['reserve_zone_api_v1_zones__zone_id__reserve__ticket_id__post']
    delete?: never
    options?: never
    head?: never
    patch?: never
    trace?: never
  }
  '/api/v1/tickets/{ticket_id}/server-transfers': {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    get?: never
    put?: never
    /** Request Transfer */
    post: operations['request_transfer_api_v1_tickets__ticket_id__server_transfers_post']
    delete?: never
    options?: never
    head?: never
    patch?: never
    trace?: never
  }
  '/api/v1/tickets/{ticket_id}/server-transfers/{transfer_id}/accept': {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    get?: never
    put?: never
    /** Accept Transfer */
    post: operations['accept_transfer_api_v1_tickets__ticket_id__server_transfers__transfer_id__accept_post']
    delete?: never
    options?: never
    head?: never
    patch?: never
    trace?: never
  }
  '/api/v1/equipment': {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    /** Equipment */
    get: operations['equipment_api_v1_equipment_get']
    put?: never
    post?: never
    delete?: never
    options?: never
    head?: never
    patch?: never
    trace?: never
  }
  '/api/v1/equipment/skipped-starts/{instruction_id}/reconcile': {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    get?: never
    put?: never
    /** Reconcile */
    post: operations['reconcile_api_v1_equipment_skipped_starts__instruction_id__reconcile_post']
    delete?: never
    options?: never
    head?: never
    patch?: never
    trace?: never
  }
  '/api/v1/metrics': {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    /** Metrics */
    get: operations['metrics_api_v1_metrics_get']
    put?: never
    post?: never
    delete?: never
    options?: never
    head?: never
    patch?: never
    trace?: never
  }
  '/api/v1/config': {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    /** Configuration */
    get: operations['configuration_api_v1_config_get']
    put?: never
    post?: never
    delete?: never
    options?: never
    head?: never
    patch?: never
    trace?: never
  }
  '/api/v1/optimizer/diagnostics': {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    /** Diagnostics */
    get: operations['diagnostics_api_v1_optimizer_diagnostics_get']
    put?: never
    post?: never
    delete?: never
    options?: never
    head?: never
    patch?: never
    trace?: never
  }
  '/api/v1/demo/reset': {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    get?: never
    put?: never
    /** Reset */
    post: operations['reset_api_v1_demo_reset_post']
    delete?: never
    options?: never
    head?: never
    patch?: never
    trace?: never
  }
}
export type webhooks = Record<string, never>
export interface components {
  schemas: {
    /** BacklogPoint */
    BacklogPoint: {
      /**
       * At
       * Format: date-time
       */
      at: string
      /** Tickets */
      tickets: number
      /** Drinks */
      drinks: number
    }
    /** Bartender */
    Bartender: {
      /** Id */
      id: string
      /**
       * Clocked In
       * @default false
       */
      clocked_in: boolean
      /** Active Instruction Id */
      active_instruction_id: string | null
      /** Display Name */
      display_name: string | null
    }
    /** Batch */
    Batch: {
      /** Id */
      id: string
      /** Drink Ids */
      drink_ids: string[]
    }
    /**
     * BatchPolicy
     * @description Conservative grouping permissions, not a physical recipe validation engine.
     *
     *     Matching group is necessary, not sufficient: both definitions must explicitly
     *     opt into cross-definition batching and mixed-modifier preparation.
     */
    BatchPolicy: {
      /** Group */
      group: string
      /**
       * Max Size
       * @default 1
       */
      max_size: number
      /**
       * Allow Cross Definition
       * @default false
       */
      allow_cross_definition: boolean
      /**
       * Allow Mixed Modifiers
       * @default false
       */
      allow_mixed_modifiers: boolean
    }
    /** Commitment */
    Commitment: {
      /** Revision */
      revision: number
      /** Rejection Reason */
      rejection_reason: string | null
    }
    /** Configuration */
    Configuration: {
      /**
       * Mode
       * @default unauthenticated_local_demo
       * @constant
       */
      mode: 'unauthenticated_local_demo'
      /** Demo Reset Enabled */
      demo_reset_enabled: boolean
      optimizer: components['schemas']['HybridConfig']
      objective: components['schemas']['EvaluationConfig']
      duration: components['schemas']['DurationConfig']
      /** Estimated Pickup Seconds */
      estimated_pickup_seconds: number
    }
    /** CurrentInstruction */
    CurrentInstruction: {
      /** Session Id */
      session_id: string
      /** Revision */
      revision: number
      instruction: components['schemas']['Instruction'] | null
      /** Drinks */
      drinks: components['schemas']['Drink'][]
    }
    /** DispatchAction */
    DispatchAction: {
      /** Instruction Id */
      instruction_id: string
      kind: components['schemas']['InstructionType']
      /** Bartender Id */
      bartender_id: string
      /** Drink Ids */
      drink_ids: string[]
      /** Final Drink Ids */
      final_drink_ids: string[]
      /** Predecessor Ids */
      predecessor_ids: string[]
      /** Equipment Job Id */
      equipment_job_id: string | null
      /** Batch Id */
      batch_id: string | null
      /** Staging Destinations */
      staging_destinations: {
        [key: string]: string
      }
    }
    /** DispatchDiagnostics */
    DispatchDiagnostics: {
      /** Reason */
      reason:
        | (
            | 'selected_action_ineligible'
            | 'no_feasible_continuation'
            | 'planning_exception'
            | 'commitment_rejected'
          )
        | (
            | 'selected_continuation_committed'
            | 'superseded'
            | 'no_work_available'
          )
      /** Checked Revision */
      checked_revision: number
      /** Selected Objective */
      selected_objective: number | null
      /** Fifo Objective */
      fifo_objective: number | null
      /** Selected Wait Cost */
      selected_wait_cost: number | null
      /** Fifo Wait Cost */
      fifo_wait_cost: number | null
      selected_action: components['schemas']['DispatchAction'] | null
      /** Predicted Start Seconds */
      predicted_start_seconds: number | null
      /** Immediate Status */
      immediate_status:
        | (
            | 'eligible'
            | 'future_start'
            | 'bartender_unavailable'
            | 'predecessor_incomplete'
            | 'equipment_capacity'
            | 'equipment_finish_pending'
            | 'staging_reservation_rejected'
          )
        | null
      selected_commitment: components['schemas']['Commitment'] | null
      /**
       * Baseline Equivalence
       * @enum {string}
       */
      baseline_equivalence: 'equivalent' | 'different' | 'unknown'
      /** Fifo Fallbacks */
      fifo_fallbacks: components['schemas']['FifoFallback'][]
      issued_action: components['schemas']['DispatchAction'] | null
      /** Planning Error */
      planning_error: string | null
    }
    /** DispatchSummary */
    DispatchSummary: {
      /** Optimized Selections */
      optimized_selections: {
        [key: string]: number
      }
      /** Optimized Commitment Attempts */
      optimized_commitment_attempts: number
      /** Optimized Commitments */
      optimized_commitments: number
      /** Committed Instructions */
      committed_instructions: {
        [key: string]: number
      }
      /** Optimized Passes With Fallback */
      optimized_passes_with_fallback: number
      /** Optimized Fallback Percent */
      optimized_fallback_percent: number | null
      /** Fallback Invocations After Optimized Selection */
      fallback_invocations_after_optimized_selection: number
      /** Successful Fallbacks */
      successful_fallbacks: number
      /** Unsuccessful Fallbacks */
      unsuccessful_fallbacks: number
      /** Superseded Fallbacks */
      superseded_fallbacks: number
      /** Fallback Triggers */
      fallback_triggers: {
        [key: string]: number
      }
      /** Controller Rejections */
      controller_rejections: {
        [key: string]: number
      }
      /** Fifo Equivalence */
      fifo_equivalence: {
        [key: string]: number
      }
      /** Optimized Selections Without Immediate Work */
      optimized_selections_without_immediate_work: number
      /** Superseded Passes */
      superseded_passes: number
    }
    /** Drink */
    Drink: {
      /** Id */
      id: string
      /** Ticket Id */
      ticket_id: string
      /** Definition Id */
      definition_id: string
      /**
       * Modifiers
       * @default []
       */
      modifiers: string[]
      /** @default NOT_STARTED */
      state: components['schemas']['DrinkState']
    }
    /** DrinkDefinition */
    DrinkDefinition: {
      /** Id */
      id: string
      /** Name */
      name: string
      preparation: components['schemas']['PreparationProfile']
      quality: components['schemas']['QualityProfile']
      batching: components['schemas']['BatchPolicy']
    }
    DurationConfig: {
      per_modified_drink_seconds: number
      per_extra_modifier_variant_seconds: number
      per_extra_glassware_kind_seconds: number
      per_extra_ingredient_group_seconds: number
      per_extra_staging_zone_seconds: number
      preparation_family_switch_seconds: number
      retrieval_first_drink_seconds: number
      retrieval_additional_drink_seconds: number
      per_extra_prelaid_glass_savings_seconds: number
      per_repeated_glass_kind_savings_seconds: number
      per_shared_ingredient_group_savings_seconds: number
      per_shared_tool_group_savings_seconds: number
      per_extra_grouped_drink_coordination_seconds: number
      per_extra_preparation_family_in_group_seconds: number
      max_grouped_setup_savings_fraction: number
      consecutive_same_glassware_seconds: number
      consecutive_shared_ingredient_seconds: number
      consecutive_shared_tool_seconds: number
      max_consecutive_savings_fraction: number
    }
    /** Equipment */
    Equipment: {
      /** Id */
      id: string
      /** Kind */
      kind: string
      /**
       * Capacity
       * @default 1
       */
      capacity: number
    }
    /** EquipmentJob */
    EquipmentJob: {
      /** Id */
      id: string
      /** Equipment Id */
      equipment_id: string
      /** Drink Ids */
      drink_ids: string[]
      /**
       * Estimated Duration
       * Format: duration
       */
      estimated_duration: string
      /** @default NOT_STARTED */
      state: components['schemas']['EquipmentJobState']
      /** Started At */
      started_at: string | null
      /** Estimated Finish At */
      estimated_finish_at: string | null
    }
    /**
     * EquipmentJobState
     * @enum {string}
     */
    EquipmentJobState: 'NOT_STARTED' | 'STARTED' | 'DONE'
    /** EquipmentView */
    EquipmentView: {
      /** Units */
      units: components['schemas']['Equipment'][]
      /** Jobs */
      jobs: components['schemas']['EquipmentJob'][]
      /** Occupied Job Ids */
      occupied_job_ids: string[]
      /** Uncertain Job Ids */
      uncertain_job_ids: string[]
      /** Free Slots By Equipment Id */
      free_slots_by_equipment_id: {
        [key: string]: number
      }
    }
    /** ErrorDetail */
    ErrorDetail: {
      /** Code */
      code: string
      /** Message */
      message: string
      /** Issues */
      issues?:
        | {
            [key: string]: unknown
          }[]
        | null
    }
    /** ErrorResponse */
    ErrorResponse: {
      error: components['schemas']['ErrorDetail']
    }
    EvaluationConfig: {
      time_weight: number
      quality_weight: number
      time_scale: number
      quality_scale: number
      lateness_threshold_seconds: number | null
      lateness_penalty_per_second_squared: number
      estimated_equipment_clear_seconds: number
      estimated_pickup_delay_seconds: number | null
      reserve_on_equipment_start: boolean
    }
    /** FifoFallback */
    FifoFallback: {
      /**
       * Trigger
       * @enum {string}
       */
      trigger:
        | 'selected_action_ineligible'
        | 'no_feasible_continuation'
        | 'planning_exception'
        | 'commitment_rejected'
      proposed: components['schemas']['DispatchAction'] | null
      commitment: components['schemas']['Commitment'] | null
      committed: components['schemas']['DispatchAction'] | null
      /** Planning Error */
      planning_error: string | null
      /**
       * Equivalence
       * @default unknown
       * @enum {string}
       */
      equivalence: 'equivalent' | 'different' | 'unknown'
    }
    /** Health */
    Health: {
      /**
       * Status
       * @default ok
       * @constant
       */
      status: 'ok'
    }
    HybridConfig: {
      budget: components['schemas']['PlanningBudget']
      heuristic: components['schemas']['SearchBudget']
      candidates: components['schemas']['MilpCandidateConfig']
      solver: components['schemas']['MilpSolverConfig']
      max_tickets: number
      max_operations: number
    }
    /** HybridDiagnostics */
    HybridDiagnostics: {
      /**
       * Outstanding Tickets
       * @default 0
       */
      outstanding_tickets: number
      /**
       * Outstanding Drinks
       * @default 0
       */
      outstanding_drinks: number
      /** Outstanding Operations */
      outstanding_operations: number | null
      /**
       * Scope Ticket Ids
       * @default []
       */
      scope_ticket_ids: string[]
      /**
       * Scope Operations
       * @default 0
       */
      scope_operations: number
      /**
       * Restricted Scope
       * @default false
       */
      restricted_scope: boolean
      /** Initial Objective */
      initial_objective: number | null
      /** Initial Error */
      initial_error: string | null
      /** Heuristic Objective */
      heuristic_objective: number | null
      /** Milp Independent Objective */
      milp_independent_objective: number | null
      /**
       * Selected Source
       * @default none
       */
      selected_source: string
      /** Milp Skip Reason */
      milp_skip_reason: string | null
      /** Milp Rejection Reason */
      milp_rejection_reason: string | null
      /**
       * Budget Operations
       * @default 0
       */
      budget_operations: number
      /** Budget Exhaustion */
      budget_exhaustion: string | null
      /**
       * Deadline Overrun Seconds
       * @default 0
       */
      deadline_overrun_seconds: number
      /** Stage Seconds */
      stage_seconds: {
        [key: string]: number
      }
      /**
       * Total Seconds
       * @default 0
       */
      total_seconds: number
      /** Dispatch Source */
      dispatch_source: string | null
      /**
       * Fallback Used
       * @default false
       */
      fallback_used: boolean
      /**
       * Stale Plan Rejections
       * @default 0
       */
      stale_plan_rejections: number
      /**
       * Commitment Rejections
       * @default 0
       */
      commitment_rejections: number
    }
    /** Instruction */
    Instruction: {
      /** Id */
      id: string
      kind: components['schemas']['InstructionType']
      /** Drink Ids */
      drink_ids: string[]
      /** Description */
      description: string
      /** Batch Id */
      batch_id: string | null
      /**
       * Final Drink Ids
       * @default []
       */
      final_drink_ids: string[]
      /**
       * Predecessor Instruction Ids
       * @default []
       */
      predecessor_instruction_ids: string[]
      /** Equipment Job Id */
      equipment_job_id: string | null
      /** Bartender Id */
      bartender_id: string | null
      /** @default NOT_STARTED */
      state: components['schemas']['InstructionState']
      /** Displayed At */
      displayed_at: string | null
      /** Resolved At */
      resolved_at: string | null
      /**
       * Staging Destinations
       * @default []
       */
      staging_destinations: [string, string][]
    }
    MilpCandidateConfig: {
      max_group_size: number
      max_groups: number
      max_probes: number
    }
    /**
     * MilpDiagnostics
     * @description Solver statistics and separately measured end-to-end planning phases.
     */
    MilpDiagnostics: {
      /** Solver Time Limit Seconds */
      solver_time_limit_seconds: number | null
      /** Termination */
      termination: string | null
      /**
       * Solver Has Incumbent
       * @default false
       */
      solver_has_incumbent: boolean
      /** Solver Objective */
      solver_objective: number | null
      /** Best Bound */
      best_bound: number | null
      /** Achieved Gap */
      achieved_gap: number | null
      /** Warm Start Status */
      warm_start_status: string | null
      /** Warm Start Message */
      warm_start_message: string | null
      /** Solution Source */
      solution_source: string | null
      /** Message */
      message: string | null
      /** Evaluated T */
      evaluated_t: number | null
      /** Evaluated Q */
      evaluated_q: number | null
      /** Evaluated Outstanding Wait */
      evaluated_outstanding_wait: number | null
      /** Evaluated Ticket Completion */
      evaluated_ticket_completion: number | null
      /** Arrival Offset */
      arrival_offset: number | null
      /** Historical Wait */
      historical_wait: number | null
      /** Lateness Cost */
      lateness_cost: number | null
      /** Max Start Left Shift Seconds */
      max_start_left_shift_seconds: number | null
      /** Objective Left Shift */
      objective_left_shift: number | null
      /**
       * Operations
       * @default 0
       */
      operations: number
      /**
       * Candidate Groups
       * @default 0
       */
      candidate_groups: number
      /**
       * Mandatory Groups
       * @default 0
       */
      mandatory_groups: number
      /**
       * Mandatory Pool Overflow
       * @default 0
       */
      mandatory_pool_overflow: number
      /**
       * Mandatory Groups Over Size Limit
       * @default 0
       */
      mandatory_groups_over_size_limit: number
      /**
       * Candidate Probes
       * @default 0
       */
      candidate_probes: number
      /**
       * Group Limit Reached
       * @default false
       */
      group_limit_reached: boolean
      /**
       * Probe Limit Reached
       * @default false
       */
      probe_limit_reached: boolean
      /**
       * Binary Variables
       * @default 0
       */
      binary_variables: number
      /**
       * Continuous Variables
       * @default 0
       */
      continuous_variables: number
      /**
       * Constraints
       * @default 0
       */
      constraints: number
      /**
       * Sequencing Arcs
       * @default 0
       */
      sequencing_arcs: number
      /**
       * Equipment Jobs
       * @default 0
       */
      equipment_jobs: number
      /**
       * Equipment Variables
       * @default 0
       */
      equipment_variables: number
      /**
       * Equipment Constraints
       * @default 0
       */
      equipment_constraints: number
      /**
       * Staging Variables
       * @default 0
       */
      staging_variables: number
      /**
       * Staging Constraints
       * @default 0
       */
      staging_constraints: number
      /** Staging Preference Status */
      staging_preference_status: string | null
      /**
       * Snapshot Seconds
       * @default 0
       */
      snapshot_seconds: number
      /**
       * Candidate Generation Seconds
       * @default 0
       */
      candidate_generation_seconds: number
      /**
       * Model Construction Seconds
       * @default 0
       */
      model_construction_seconds: number
      /**
       * Warm Start Validation Seconds
       * @default 0
       */
      warm_start_validation_seconds: number
      /**
       * Solver Translation Seconds
       * @default 0
       */
      solver_translation_seconds: number
      /**
       * Solver Seconds
       * @default 0
       */
      solver_seconds: number
      /**
       * Decoding Seconds
       * @default 0
       */
      decoding_seconds: number
      /**
       * Evaluation Seconds
       * @default 0
       */
      evaluation_seconds: number
      /**
       * Decoding Evaluation Seconds
       * @default 0
       */
      decoding_evaluation_seconds: number
      /**
       * Total Seconds
       * @default 0
       */
      total_seconds: number
      /** Solver Node Limit */
      solver_node_limit: number | null
      /** Solver Nodes */
      solver_nodes: number | null
      /**
       * Warm Start Available
       * @default false
       */
      warm_start_available: boolean
    }
    MilpSolverConfig: {
      time_limit_seconds: number
      relative_gap: number
      absolute_gap: number
      max_nodes: number | null
    }
    /** ObjectiveWeights */
    ObjectiveWeights: {
      /** Time Weight */
      time_weight: number
      /** Quality Weight */
      quality_weight: number
    }
    /** OperationalMetrics */
    OperationalMetrics: {
      /** Session Id */
      session_id: string
      /** Revision */
      revision: number
      /** Tickets Received */
      tickets_received: number
      /** Tickets Ready */
      tickets_ready: number
      /** Tickets Ready For Pickup */
      tickets_ready_for_pickup: number
      /** Tickets Collected */
      tickets_collected: number
      /** Drinks Ready */
      drinks_ready: number
      /** Instructions Done */
      instructions_done: number
      /** Instructions Skipped */
      instructions_skipped: number
      /** Total Ready Wait Seconds */
      total_ready_wait_seconds: number
      ready_wait_seconds: components['schemas']['WaitStatistics'] | null
      /** Reserved Zones */
      reserved_zones: number
      /** Reserved Drink Positions */
      reserved_drink_positions: number
      /** Occupied Equipment Slots */
      occupied_equipment_slots: number
      /**
       * Started At
       * Format: date-time
       */
      started_at: string
      /**
       * Measured At
       * Format: date-time
       */
      measured_at: string
      ready_to_pickup_seconds: components['schemas']['WaitStatistics'] | null
      /** Recorded Ready Waits */
      recorded_ready_waits: number
      /** Recorded Pickup Waits */
      recorded_pickup_waits: number
      /** Backlog */
      backlog: components['schemas']['BacklogPoint'][]
      bartender_utilization: components['schemas']['Utilization']
      equipment_utilization: components['schemas']['Utilization']
      staging_utilization: components['schemas']['Utilization']
    }
    /** OptimizerReport */
    OptimizerReport: {
      /** Planning Pass Id */
      planning_pass_id: string
      /** Sequence */
      sequence: number
      /** Session Id */
      session_id: string
      /** Planned From Revision */
      planned_from_revision: number
      /**
       * Planned At
       * Format: date-time
       */
      planned_at: string
      /**
       * Outcome
       * @enum {string}
       */
      outcome: 'issued' | 'idle' | 'rejected' | 'superseded'
      /** Planning Failed */
      planning_failed: boolean
      /** Scored Ticket Count */
      scored_ticket_count: number | null
      comparison: components['schemas']['PlanComparison'] | null
      objective_weights: components['schemas']['ObjectiveWeights']
      /** Selected Source */
      selected_source: string | null
      /** Committed Source */
      committed_source: string | null
      /** Heuristic Improvements */
      heuristic_improvements: number
      /** Milp Improved Incumbent */
      milp_improved_incumbent: boolean | null
      /** Solver Termination */
      solver_termination: string | null
      /** Elapsed Seconds */
      elapsed_seconds: number
      /** Fallback Used */
      fallback_used: boolean
      /** Commitment Rejections */
      commitment_rejections: number
      /** Error */
      error: string | null
      planning: components['schemas']['HybridDiagnostics'] | null
      milp: components['schemas']['MilpDiagnostics'] | null
      /** Predicted Score */
      predicted_score: number | null
      /** Predicted Time Cost */
      predicted_time_cost: number | null
      /** Predicted Quality Cost */
      predicted_quality_cost: number | null
      dispatch: components['schemas']['DispatchDiagnostics'] | null
    }
    /** OptimizerStatus */
    OptimizerStatus: {
      /**
       * Status
       * @default ok
       * @constant
       */
      status: 'ok'
      /** Session Id */
      session_id: string
      /** Revision */
      revision: number
      /** Solver Unavailable Reason */
      solver_unavailable_reason: string | null
      /** Counters */
      counters: {
        [key: string]: number
      }
      latest: components['schemas']['OptimizerReport'] | null
      last_issued: components['schemas']['OptimizerReport'] | null
      session_planning: components['schemas']['PlanningSummary']
      /** Planning History */
      planning_history: components['schemas']['PlanningDecision'][]
    }
    /** OrderLine */
    OrderLine: {
      /** Definition Id */
      definition_id: string
      /**
       * Quantity
       * @default 1
       */
      quantity?: number
      /**
       * Modifiers
       * @default []
       */
      modifiers?: string[]
    }
    /** PlanComparison */
    PlanComparison: {
      /** Ticket Count */
      ticket_count: number
      /** Fifo Wait Cost */
      fifo_wait_cost: number
      /** Selected Wait Cost */
      selected_wait_cost: number
      /** Fifo Prep Seconds */
      fifo_prep_seconds: number | null
      /** Selected Prep Seconds */
      selected_prep_seconds: number | null
      /** Wait Cost Difference */
      wait_cost_difference: number
      /** Wait Cost Improvement Percent */
      wait_cost_improvement_percent: number | null
    }
    PlanningBudget: {
      max_operations: number
      max_seconds: number | null
      validation_reserve_seconds: number
      minimum_solver_seconds: number
    }
    /** PlanningDecision */
    PlanningDecision: {
      /** Planning Pass Id */
      planning_pass_id: string
      /** Sequence */
      sequence: number
      /** Session Id */
      session_id: string
      /** Planned From Revision */
      planned_from_revision: number
      /**
       * Planned At
       * Format: date-time
       */
      planned_at: string
      /**
       * Outcome
       * @enum {string}
       */
      outcome: 'issued' | 'idle' | 'rejected' | 'superseded'
      /** Planning Failed */
      planning_failed: boolean
      /** Scored Ticket Count */
      scored_ticket_count: number | null
      comparison: components['schemas']['PlanComparison'] | null
      objective_weights: components['schemas']['ObjectiveWeights']
      /** Selected Source */
      selected_source: string | null
      /** Committed Source */
      committed_source: string | null
      /** Heuristic Improvements */
      heuristic_improvements: number
      /** Milp Improved Incumbent */
      milp_improved_incumbent: boolean | null
      /** Solver Termination */
      solver_termination: string | null
      /** Elapsed Seconds */
      elapsed_seconds: number
      /** Fallback Used */
      fallback_used: boolean
      /** Commitment Rejections */
      commitment_rejections: number
      /** Error */
      error: string | null
      dispatch: components['schemas']['DispatchDiagnostics'] | null
    }
    /** PlanningLatency */
    PlanningLatency: {
      /** Count */
      count: number
      /** Min Seconds */
      min_seconds: number
      /** Mean Seconds */
      mean_seconds: number
      /** Max Seconds */
      max_seconds: number
    }
    /** PlanningSummary */
    PlanningSummary: {
      /** Completed Passes */
      completed_passes: number
      /** Comparable Passes */
      comparable_passes: number
      /** Improved Passes */
      improved_passes: number
      /** Improved Pass Percent */
      improved_pass_percent: number | null
      /** Percentage Passes */
      percentage_passes: number
      /** Peak Improvement Percent */
      peak_improvement_percent: number | null
      /** Mean Improvement Percent */
      mean_improvement_percent: number | null
      /** Selected Continuations */
      selected_continuations: {
        [key: string]: number
      }
      /** Committed Instructions */
      committed_instructions: {
        [key: string]: number
      }
      latency: components['schemas']['PlanningLatency'] | null
      /** Heuristic Improvements */
      heuristic_improvements: number
      /** Milp Improvements */
      milp_improvements: number
      /** Fallback Passes */
      fallback_passes: number
      /** Commitment Rejections */
      commitment_rejections: number
      /** Rejected Passes */
      rejected_passes: number
      /** Failed Planning Passes */
      failed_planning_passes: number
      dispatch: components['schemas']['DispatchSummary']
    }
    /**
     * PreparationProfile
     * @description Candidate inputs to an eventual instruction-duration estimator.
     *
     *     Time fields are *not* added or interpreted by the catalog. In particular,
     *     unattended processing time is distinct from bartender labor time.
     */
    PreparationProfile: {
      /** Family */
      family: string
      /** Estimated Single Seconds */
      estimated_single_seconds: number
      /** Estimated Additional Drink Seconds */
      estimated_additional_drink_seconds: number
      /**
       * Required Equipment Kinds
       * @default []
       */
      required_equipment_kinds: string[]
      /** Estimated Unattended Seconds */
      estimated_unattended_seconds: number | null
      /** Glassware Kind */
      glassware_kind: string | null
      /**
       * Ingredient Setup Groups
       * @default []
       */
      ingredient_setup_groups: string[]
      /**
       * Tool Setup Groups
       * @default []
       */
      tool_setup_groups: string[]
    }
    /**
     * QualityDimension
     * @description Qualitative degradation categories; no physical model is implied.
     * @enum {string}
     */
    QualityDimension:
      | 'TEMPERATURE'
      | 'DILUTION'
      | 'TEXTURE'
      | 'SEPARATION'
      | 'CARBONATION'
      | 'PRESENTATION'
    /**
     * QualityProfile
     * @description Configurable, uncalibrated parameters for future quality-cost models.
     */
    QualityProfile: {
      /**
       * Dimensions
       * @default []
       */
      dimensions: components['schemas']['QualityDimension'][]
      /**
       * Holding Grace Seconds
       * @default 0
       */
      holding_grace_seconds: number
      /**
       * Holding Sensitivity
       * @default 0
       */
      holding_sensitivity: number
      /**
       * Processing Grace Seconds
       * @default 0
       */
      processing_grace_seconds: number
      /**
       * Processing Sensitivity
       * @default 0
       */
      processing_sensitivity: number
    }
    /**
     * SearchBudget
     * @description Per-snapshot operation caps and optional cooperative wall-clock limit.
     */
    SearchBudget: {
      /**
       * Max Generated
       * @default 420
       */
      max_generated: number
      /**
       * Max Evaluations
       * @default 96
       */
      max_evaluations: number
      /**
       * Max Iterations
       * @default 5
       */
      max_iterations: number
      /**
       * Horizon
       * @default 18
       */
      horizon: number
      /**
       * Max Seconds
       * @default 0.045
       */
      max_seconds: number | null
    }
    /** ServerTransfer */
    ServerTransfer: {
      /** Id */
      id: string
      /** Receiving Server Id */
      receiving_server_id: string
    }
    /** SnapshotView */
    SnapshotView: {
      /** Session Id */
      session_id: string
      /** Revision */
      revision: number
      /**
       * Published At
       * Format: date-time
       */
      published_at: string
      /** Tickets */
      tickets: components['schemas']['TicketView'][]
      /** Ready For Pickup Ticket Ids */
      ready_for_pickup_ticket_ids: string[]
      /** Bartenders */
      bartenders: components['schemas']['Bartender'][]
      /** Instructions */
      instructions: components['schemas']['Instruction'][]
      /** Batches */
      batches: components['schemas']['Batch'][]
      equipment: components['schemas']['EquipmentView']
      /** Zones */
      zones: components['schemas']['Zone'][]
      /** Zone Order */
      zone_order: string[]
      /** Servers */
      servers: {
        [key: string]: string
      }
      /** Recipe Names */
      recipe_names: {
        [key: string]: string
      }
      /** Reconciled Equipment Starts */
      reconciled_equipment_starts: [string, string][]
    }
    /** TicketIntake */
    TicketIntake: {
      /** Id */
      id: string
      /** Server Id */
      server_id?: string | null
      /** Display Number */
      display_number?: string | null
      /** Pos Reference */
      pos_reference?: string | null
      /** Drinks */
      drinks: components['schemas']['OrderLine'][]
    }
    /**
     * TicketState
     * @enum {string}
     */
    TicketState: 'NOT_STARTED' | 'STARTED' | 'READY'
    /** TicketView */
    TicketView: {
      /** Id */
      id: string
      /** Display Number */
      display_number: string
      /** Pos Reference */
      pos_reference: string | null
      /**
       * Arrived At
       * Format: date-time
       */
      arrived_at: string
      /** Ready At */
      ready_at: string | null
      /** Collected At */
      collected_at: string | null
      /** Completed Drinks */
      completed_drinks: number
      /** Drinks */
      drinks: components['schemas']['Drink'][]
      state: components['schemas']['TicketState']
      /** Collected */
      collected: boolean
      /** Zone Ids */
      zone_ids: string[]
      /** Server Id */
      server_id: string | null
      /** Server Name */
      server_name: string | null
      pending_server_transfer: components['schemas']['ServerTransfer'] | null
    }
    /** TransferAcceptance */
    TransferAcceptance: {
      /** Server Id */
      server_id: string
    }
    /** TransferRequest */
    TransferRequest: {
      /** Server Id */
      server_id: string
      /** Receiving Server Id */
      receiving_server_id: string
    }
    /** Utilization */
    Utilization: {
      /** Occupied Seconds */
      occupied_seconds: number
      /** Capacity Seconds */
      capacity_seconds: number
    }
    /** WaitStatistics */
    WaitStatistics: {
      /** Mean */
      mean: number
      /** Median */
      median: number
      /** P90 */
      p90: number
      /** P95 */
      p95: number
      /** Maximum */
      maximum: number
    }
    /** Zone */
    Zone: {
      /** Id */
      id: string
      /**
       * Capacity
       * @default 1
       */
      capacity: number
      /** @default AVAILABLE */
      state: components['schemas']['ZoneState']
      /** Ticket Id */
      ticket_id: string | null
      /**
       * Drink Ids
       * @default []
       */
      drink_ids: string[]
    }
    /**
     * ZoneState
     * @enum {string}
     */
    ZoneState: 'AVAILABLE' | 'ASSIGNED' | 'READY'
  }
  responses: never
  parameters: never
  requestBodies: never
  headers: never
  pathItems: never
}
export type $defs = Record<string, never>
export interface operations {
  health_api_v1_health_get: {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    requestBody?: never
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['Health']
        }
      }
      /** @description Forbidden */
      403: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Not Found */
      404: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Conflict */
      409: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Unprocessable Entity */
      422: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
    }
  }
  operational_state_api_v1_state_get: {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    requestBody?: never
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['SnapshotView']
        }
      }
      /** @description Forbidden */
      403: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Not Found */
      404: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Conflict */
      409: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Unprocessable Entity */
      422: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
    }
  }
  catalog_api_v1_catalog_get: {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    requestBody?: never
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['DrinkDefinition'][]
        }
      }
      /** @description Forbidden */
      403: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Not Found */
      404: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Conflict */
      409: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Unprocessable Entity */
      422: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
    }
  }
  tickets_api_v1_tickets_get: {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    requestBody?: never
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['TicketView'][]
        }
      }
      /** @description Forbidden */
      403: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Not Found */
      404: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Conflict */
      409: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Unprocessable Entity */
      422: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
    }
  }
  intake_api_v1_tickets_post: {
    parameters: {
      query?: never
      header: {
        'X-BarBuddy-Session': string
        'Idempotency-Key': string
      }
      path?: never
      cookie?: never
    }
    requestBody: {
      content: {
        'application/json': components['schemas']['TicketIntake']
      }
    }
    responses: {
      /** @description Successful Response */
      201: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['SnapshotView']
        }
      }
      /** @description Forbidden */
      403: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Not Found */
      404: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Conflict */
      409: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Unprocessable Entity */
      422: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
    }
  }
  ticket_api_v1_tickets__ticket_id__get: {
    parameters: {
      query?: never
      header?: never
      path: {
        ticket_id: string
      }
      cookie?: never
    }
    requestBody?: never
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['TicketView']
        }
      }
      /** @description Forbidden */
      403: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Not Found */
      404: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Conflict */
      409: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Unprocessable Entity */
      422: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
    }
  }
  bartenders_api_v1_bartenders_get: {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    requestBody?: never
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['Bartender'][]
        }
      }
      /** @description Forbidden */
      403: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Not Found */
      404: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Conflict */
      409: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Unprocessable Entity */
      422: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
    }
  }
  clock_in_api_v1_bartenders__bartender_id__clock_in_post: {
    parameters: {
      query?: never
      header: {
        'X-BarBuddy-Session': string
        'Idempotency-Key': string
      }
      path: {
        bartender_id: string
      }
      cookie?: never
    }
    requestBody?: never
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['SnapshotView']
        }
      }
      /** @description Forbidden */
      403: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Not Found */
      404: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Conflict */
      409: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Unprocessable Entity */
      422: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
    }
  }
  clock_out_api_v1_bartenders__bartender_id__clock_out_post: {
    parameters: {
      query?: never
      header: {
        'X-BarBuddy-Session': string
        'Idempotency-Key': string
      }
      path: {
        bartender_id: string
      }
      cookie?: never
    }
    requestBody?: never
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['SnapshotView']
        }
      }
      /** @description Forbidden */
      403: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Not Found */
      404: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Conflict */
      409: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Unprocessable Entity */
      422: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
    }
  }
  current_instruction_api_v1_bartenders__bartender_id__instruction_get: {
    parameters: {
      query?: never
      header?: never
      path: {
        bartender_id: string
      }
      cookie?: never
    }
    requestBody?: never
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['CurrentInstruction']
        }
      }
      /** @description Forbidden */
      403: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Not Found */
      404: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Conflict */
      409: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Unprocessable Entity */
      422: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
    }
  }
  done_api_v1_bartenders__bartender_id__instructions__instruction_id__done_post: {
    parameters: {
      query?: never
      header: {
        'X-BarBuddy-Session': string
        'Idempotency-Key': string
      }
      path: {
        bartender_id: string
        instruction_id: string
      }
      cookie?: never
    }
    requestBody?: never
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['SnapshotView']
        }
      }
      /** @description Forbidden */
      403: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Not Found */
      404: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Conflict */
      409: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Unprocessable Entity */
      422: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
    }
  }
  skip_api_v1_bartenders__bartender_id__instructions__instruction_id__skip_post: {
    parameters: {
      query?: never
      header: {
        'X-BarBuddy-Session': string
        'Idempotency-Key': string
      }
      path: {
        bartender_id: string
        instruction_id: string
      }
      cookie?: never
    }
    requestBody?: never
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['SnapshotView']
        }
      }
      /** @description Forbidden */
      403: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Not Found */
      404: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Conflict */
      409: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Unprocessable Entity */
      422: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
    }
  }
  ready_for_pickup_api_v1_pickup_get: {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    requestBody?: never
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['TicketView'][]
        }
      }
      /** @description Forbidden */
      403: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Not Found */
      404: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Conflict */
      409: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Unprocessable Entity */
      422: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
    }
  }
  collect_api_v1_tickets__ticket_id__collect_post: {
    parameters: {
      query?: never
      header: {
        'X-BarBuddy-Session': string
        'Idempotency-Key': string
      }
      path: {
        ticket_id: string
      }
      cookie?: never
    }
    requestBody?: never
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['SnapshotView']
        }
      }
      /** @description Forbidden */
      403: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Not Found */
      404: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Conflict */
      409: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Unprocessable Entity */
      422: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
    }
  }
  zones_api_v1_zones_get: {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    requestBody?: never
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['Zone'][]
        }
      }
      /** @description Forbidden */
      403: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Not Found */
      404: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Conflict */
      409: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Unprocessable Entity */
      422: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
    }
  }
  reserve_zone_api_v1_zones__zone_id__reserve__ticket_id__post: {
    parameters: {
      query?: never
      header: {
        'X-BarBuddy-Session': string
        'Idempotency-Key': string
      }
      path: {
        zone_id: string
        ticket_id: string
      }
      cookie?: never
    }
    requestBody?: never
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['SnapshotView']
        }
      }
      /** @description Forbidden */
      403: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Not Found */
      404: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Conflict */
      409: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Unprocessable Entity */
      422: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
    }
  }
  request_transfer_api_v1_tickets__ticket_id__server_transfers_post: {
    parameters: {
      query?: never
      header: {
        'X-BarBuddy-Session': string
        'Idempotency-Key': string
      }
      path: {
        ticket_id: string
      }
      cookie?: never
    }
    requestBody: {
      content: {
        'application/json': components['schemas']['TransferRequest']
      }
    }
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['SnapshotView']
        }
      }
      /** @description Forbidden */
      403: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Not Found */
      404: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Conflict */
      409: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Unprocessable Entity */
      422: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
    }
  }
  accept_transfer_api_v1_tickets__ticket_id__server_transfers__transfer_id__accept_post: {
    parameters: {
      query?: never
      header: {
        'X-BarBuddy-Session': string
        'Idempotency-Key': string
      }
      path: {
        ticket_id: string
        transfer_id: string
      }
      cookie?: never
    }
    requestBody: {
      content: {
        'application/json': components['schemas']['TransferAcceptance']
      }
    }
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['SnapshotView']
        }
      }
      /** @description Forbidden */
      403: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Not Found */
      404: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Conflict */
      409: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Unprocessable Entity */
      422: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
    }
  }
  equipment_api_v1_equipment_get: {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    requestBody?: never
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['EquipmentView']
        }
      }
      /** @description Forbidden */
      403: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Not Found */
      404: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Conflict */
      409: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Unprocessable Entity */
      422: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
    }
  }
  reconcile_api_v1_equipment_skipped_starts__instruction_id__reconcile_post: {
    parameters: {
      query?: never
      header: {
        'X-BarBuddy-Session': string
        'Idempotency-Key': string
      }
      path: {
        instruction_id: string
      }
      cookie?: never
    }
    requestBody?: never
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['SnapshotView']
        }
      }
      /** @description Forbidden */
      403: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Not Found */
      404: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Conflict */
      409: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Unprocessable Entity */
      422: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
    }
  }
  metrics_api_v1_metrics_get: {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    requestBody?: never
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['OperationalMetrics']
        }
      }
      /** @description Forbidden */
      403: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Not Found */
      404: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Conflict */
      409: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Unprocessable Entity */
      422: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
    }
  }
  configuration_api_v1_config_get: {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    requestBody?: never
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['Configuration']
        }
      }
      /** @description Forbidden */
      403: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Not Found */
      404: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Conflict */
      409: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Unprocessable Entity */
      422: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
    }
  }
  diagnostics_api_v1_optimizer_diagnostics_get: {
    parameters: {
      query?: never
      header?: never
      path?: never
      cookie?: never
    }
    requestBody?: never
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['OptimizerStatus']
        }
      }
      /** @description Forbidden */
      403: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Not Found */
      404: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Conflict */
      409: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Unprocessable Entity */
      422: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
    }
  }
  reset_api_v1_demo_reset_post: {
    parameters: {
      query?: never
      header: {
        'X-BarBuddy-Session': string
        'Idempotency-Key': string
      }
      path?: never
      cookie?: never
    }
    requestBody?: never
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['SnapshotView']
        }
      }
      /** @description Forbidden */
      403: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Not Found */
      404: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Conflict */
      409: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
      /** @description Unprocessable Entity */
      422: {
        headers: {
          [name: string]: unknown
        }
        content: {
          'application/json': components['schemas']['ErrorResponse']
        }
      }
    }
  }
}
