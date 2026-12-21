# Exigences et tests

Généré par `scripts/traceability.py` : ne pas modifier à la main.

Chaque exigence `R-` des spécifications du service, du MCP, de l'extension et du CLI, et les
tests qui la vérifient. Un test la nomme dans son nom, dans sa docstring ou, pour
l'extension, dans son titre. Une exigence
qu'aucun test ne peut vérifier dit comment elle l'est, en italique.

| Exigence | Tests |
|---|---|
| R-API-1 | `service/tests/test_agent_api.py::test_t_api_2_other_agent_sees_nothing` |
| R-API-2 | `service/tests/test_run_execute.py::test_r_api_2_output_in_chunks_of_64_kib` |
| R-API-3 | `service/tests/test_pages.py::test_r_api_3_summary` |
| R-API-4 | `service/tests/test_agent_api.py::test_r_api_4_list_order_and_limit` |
| R-API-5 | `service/tests/test_run_prepare.py::test_semaphore_error` |
| R-API-6 | `service/tests/test_agent_units.py::test_t_api_5_no_code_outside_the_lists` |
| R-ARC-1 | `service/tests/test_merge_units.py::test_7_1_entry_refused`, `service/tests/test_run_entry.py::test_r_run_1_malformed` |
| R-ARC-2 | `service/tests/test_server.py` |
| R-ARC-3 | `service/tests/test_main.py::test_r_arc_3_socket_folder_missing_exits_1`, `service/tests/test_server.py`, `service/tests/test_server.py::test_r_arc_3_folder_missing_or_a_link`, `service/tests/test_server.py::test_r_arc_3_folder_of_another_account` et 6 autre(s) |
| R-ARC-4 | `service/tests/test_server.py`, `service/tests/test_state_dir.py`, `service/tests/test_storage.py`, `service/tests/test_storage.py::test_r_arc_4_second_lock_refused` |
| R-CAN-1 | `service/tests/test_signature.py::test_r_can_1_format` |
| R-CAN-2 | `service/tests/test_requests.py::test_r_can_2_payload_without_canonical_form`, `service/tests/test_signature.py::test_r_can_2_bounds_accepted`, `service/tests/test_signature.py::test_r_can_2_refused` |
| R-CAN-3 | `service/tests/test_signature.py::test_r_can_3_load_canonical`, `service/tests/test_signature.py::test_r_can_3_load_refuses` |
| R-CAN-4 | `service/tests/test_signature.py::test_t_sig_10_payload_is_canonical` |
| R-CFG-1 | `mcp/tests/test_config.py::test_r_cfg_1_each_key_named`, `service/tests/test_config.py`, `service/tests/test_config.py::test_r_cfg_1_array_of_tables`, `service/tests/test_config.py::test_r_cfg_1_empty_array` et 13 autre(s) |
| R-CFG-2 | `service/tests/test_config_values.py`, `service/tests/test_config_values.py::test_r_cfg_2_ssh_command`, `service/tests/test_config_values.py::test_r_cfg_2_ssh_command_without_key`, `service/tests/test_config_values.py::test_r_cfg_2_svn_key_open_to_others` et 3 autre(s) |
| R-CFG-3 | `service/tests/test_config_values.py::test_r_cfg_3_origin_refused`, `service/tests/test_config_values.py::test_r_cfg_3_origin_with_port`, `service/tests/test_config_values.py::test_r_cfg_3_rp_id_is_exactly_the_host` |
| R-CFG-4 | `service/tests/test_config_values.py::test_r_cfg_4_credential_id_base64url`, `service/tests/test_config_values.py::test_r_cfg_4_credential_id_shared_by_two_users`, `service/tests/test_config_values.py::test_r_cfg_4_user_without_credential` |
| R-CFG-5 | `service/tests/test_config_values.py::test_r_cfg_5_code_repository_unknown` |
| R-CFG-6 | *droits svn de l'installation : doc/installation.md* |
| R-CLI-1 | `cli/tests/test_architecture.py::test_r_cli_1_no_secret_nor_other_rights` |
| R-CLI-2 | `cli/tests/test_architecture.py::test_r_cli_2_no_code_of_the_service_nor_the_mcp` |
| R-CLI-3 | `cli/tests/test_work.py::test_r_cli_3_work_never_writes_to_trunk` |
| R-CLI-4 | `cli/tests/test_architecture.py::test_r_cli_4_signs_nothing_and_files_no_request` |
| R-CLI-5 | `cli/tests/test_config.py::test_t_cli_1_configuration_missing`, `cli/tests/test_config.py::test_t_cli_2_from_a_subfolder_through_the_command`, `cli/tests/test_config.py::test_t_cli_2_root_found_from_a_subfolder` |
| R-CLI-6 | `cli/tests/test_config.py::test_t_cli_1_key_unknown_or_invalid` |
| R-CLI-7 | `cli/tests/test_config.py::test_t_cli_1_section_missing` |
| R-CLI-8 | `cli/tests/test_architecture.py::test_r_cli_8_no_site_name_in_the_code` |
| R-CLI-9 | `cli/tests/test_work.py::test_r_cli_9_operator_without_agent_uses_the_host` |
| R-CLI-10 | `cli/tests/test_config.py::test_r_cli_10_program_that_cannot_start`, `cli/tests/test_config.py::test_r_cli_10_shown_before_run_and_failure` |
| R-CLI-11 | `cli/tests/test_config.py::test_r_cli_11_tool_from_the_venv_then_path` |
| R-CLI-12 | `cli/tests/test_config.py::test_r_cli_12_svn_options_and_peg`, `cli/tests/test_config.py::test_r_cli_12_xml_without_dtd` |
| R-CLI-13 | `cli/tests/test_config.py::test_r_cli_13_commit_needs_explicit_paths`, `cli/tests/test_publish.py::test_t_cli_3_other_session_never_committed` |
| R-CLI-14 | `cli/tests/test_config.py::test_t_cli_1_configuration_missing`, `cli/tests/test_config.py::test_t_cli_1_section_missing`, `cli/tests/test_work.py::test_t_wrk_2_folder_linked_elsewhere` |
| R-CLI-15 | `cli/tests/test_config.py::test_r_cli_15_colors_on_a_terminal_without_no_color`, `cli/tests/test_work.py::test_r_cli_15_work_help_in_french` |
| R-CLI-16 | `cli/tests/test_publish.py::test_publish_dry_run`, `cli/tests/test_publish.py::test_t_cli_4_cloture_dry_run_writes_nothing` |
| R-CLI-17 | `service/tests/test_repository.py::test_r_cli_17_cli_in_the_quality_checks` |
| R-CLI-18 | `service/tests/test_repository.py::test_r_cli_18_wheel_and_digest_in_the_release_no_pypi` |
| R-CLI-19 | `cli/tests/test_publish.py::test_t_cli_5_agent_account_refused`, `cli/tests/test_update.py::test_t_cli_5_agent_account_installs_without_commit` |
| R-CLI-20 | `cli/tests/test_publish.py::test_t_cli_5_agent_account_refused`, `cli/tests/test_update.py::test_t_cli_5_agent_account_installs_without_commit` |
| R-CLI-21 | `cli/tests/test_mcp_client.py` |
| R-CLO-1 | `cli/tests/test_publish.py::test_t_clo_1_ken_done_never_called` |
| R-CLO-2 | `cli/tests/test_publish.py::test_r_clo_2_after_done_the_next_steps_still_run` |
| R-CLO-3 | `cli/tests/test_publish.py::test_t_clo_2_run_again_without_duplicate`, `cli/tests/test_publish.py::test_t_clo_2_through_the_command` |
| R-CLO-4 | `cli/tests/test_publish.py::test_r_clo_4_help_says_human_only` |
| R-DB-1 | `service/tests/test_state_dir.py`, `service/tests/test_storage.py::test_r_db_1_base_open_to_others`, `service/tests/test_storage.py::test_r_db_1_file_and_pragmas`, `service/tests/test_storage.py::test_r_db_1_not_a_database` et 3 autre(s) |
| R-DB-2 | `service/tests/test_storage.py::test_r_db_2_newer_base_refused`, `service/tests/test_storage.py::test_r_db_2_reopen_keeps_data`, `service/tests/test_storage.py::test_r_db_2_tables_and_version` |
| R-DB-3 | `service/tests/test_storage.py::test_r_db_3_never_changed`, `service/tests/test_storage.py::test_r_db_3_never_deleted` |
| R-ENR-1 | `service/tests/test_web.py::test_r_enr_1_enroll_absent_by_default` |
| R-ENR-2 | `service/tests/test_web.py::test_r_enr_2_enroll_options`, `service/tests/test_web.py::test_r_enr_2_unknown_name_not_revealed` |
| R-ENR-3 | `service/tests/test_web.py::test_r_enr_3_backup_flag_shown` |
| R-EXT-1 | `extension/test/extension.test.js « T-EXT-15, R-EXT-1, R-EXT-3, R-EXT-29 »` |
| R-EXT-2 | `extension/test/package.test.js « R-EXT-2, R-EXT-5 »` |
| R-EXT-3 | `extension/test/extension.test.js « T-EXT-15, R-EXT-1, R-EXT-3, R-EXT-29 »` |
| R-EXT-4 | `extension/test/package.test.js « R-EXT-4 »` |
| R-EXT-5 | `extension/test/package.test.js « R-EXT-2, R-EXT-5 »` |
| R-EXT-6 | `extension/test/package.test.js « R-EXT-6 »` |
| R-EXT-7 | `extension/test/package.test.js « R-EXT-7, R-EXT-15 »` |
| R-EXT-8 | `extension/test/package.test.js « R-EXT-8 »` |
| R-EXT-9 | `extension/test/package.test.js « R-EXT-9 »` |
| R-EXT-10 | `extension/test/api.test.js « T-EXT-5, R-EXT-10 »`, `extension/test/extension.test.js « T-EXT-14, R-EXT-10 »` |
| R-EXT-11 | `extension/test/config.test.js « R-EXT-11 »`, `extension/test/extension.test.js « R-EXT-11 »`, `extension/test/extension.test.js « T-EXT-4, R-EXT-11 »`, `extension/test/tree.test.js « R-EXT-11 »` |
| R-EXT-12 | `extension/test/store.test.js « barre d'état et badge (§5.3, R-EXT-12) »` |
| R-EXT-13 | `extension/test/tree.test.js « R-EXT-13 »` |
| R-EXT-14 | `extension/test/store.test.js « T-EXT-8, R-EXT-14 »` |
| R-EXT-15 | `extension/test/package.test.js « R-EXT-7, R-EXT-15 »` |
| R-EXT-16 | `extension/test/store.test.js « R-EXT-16 »` |
| R-EXT-17 | `extension/test/store.test.js « T-EXT-7, R-EXT-17 »` |
| R-EXT-18 | `extension/test/store.test.js « R-EXT-18 »` |
| R-EXT-19 | `extension/test/tree.test.js « T-EXT-12, R-EXT-19 »` |
| R-EXT-20 | `extension/test/extension.test.js « T-EXT-1, R-EXT-20, R-EXT-21 »` |
| R-EXT-21 | `extension/test/extension.test.js « T-EXT-1, R-EXT-20, R-EXT-21 »` |
| R-EXT-22 | `extension/test/package.test.js « R-EXT-22, R-EXT-32, R-EXT-35 »` |
| R-EXT-23 | `extension/test/api.test.js « R-EXT-23 »` |
| R-EXT-24 | `extension/test/api.test.js « T-EXT-9, R-EXT-24 »` |
| R-EXT-25 | `extension/test/extension.test.js « T-EXT-9, R-EXT-25 »` |
| R-EXT-26 | `extension/test/store.test.js « R-EXT-26 »` |
| R-EXT-27 | `extension/test/api.test.js « R-EXT-27 »` |
| R-EXT-28 | `extension/test/api.test.js « R-EXT-28 »` |
| R-EXT-29 | `extension/test/extension.test.js « T-EXT-15, R-EXT-1, R-EXT-3, R-EXT-29 »` |
| R-EXT-30 | `extension/test/store.test.js « T-EXT-6, R-EXT-30 »` |
| R-EXT-31 | `service/tests/test_repository.py::test_r_ext_31_extension_in_the_quality_checks` |
| R-EXT-32 | `extension/test/package.test.js « R-EXT-22, R-EXT-32, R-EXT-35 »` |
| R-EXT-33 | `extension/test/package.test.js « R-EXT-33 »` |
| R-EXT-34 | `extension/test/package.test.js « R-EXT-34 »` |
| R-EXT-35 | `extension/test/package.test.js « R-EXT-22, R-EXT-32, R-EXT-35 »` |
| R-LOG-1 | `service/tests/test_clock_journal.py`, `service/tests/test_clock_journal.py::test_r_log_1_one_json_line_per_event`, `service/tests/test_clock_journal.py::test_r_log_1_standard_output` |
| R-LOG-2 | `service/tests/test_clock_journal.py::test_r_log_2_events_of_the_specification` |
| R-LOG-3 | `service/tests/test_merge_execute.py::test_t_mrg_ok_committed_with_its_lines`, `service/tests/test_run_execute.py::test_run_done` |
| R-MCP-1 | `mcp/tests/test_architecture.py`, `mcp/tests/test_architecture.py::test_r_mcp_1_r_mcp_30_imports` |
| R-MCP-2 | `mcp/tests/test_architecture.py::test_r_mcp_2_r_mcp_30_only_the_service_socket` |
| R-MCP-3 | `mcp/tests/test_architecture.py::test_r_mcp_3_security_rules_left_to_the_service`, `mcp/tests/test_tools.py` |
| R-MCP-4 | `mcp/tests/test_architecture.py`, `mcp/tests/test_architecture.py::test_r_mcp_4_nothing_that_decides` |
| R-MCP-5 | `mcp/tests/test_config.py` |
| R-MCP-6 | `mcp/tests/test_config.py`, `mcp/tests/test_config.py::test_r_mcp_6_ipv6_loopback` |
| R-MCP-7 | `mcp/tests/test_main.py`, `mcp/tests/test_main.py::test_r_mcp_7_new_token` |
| R-MCP-8 | `mcp/tests/test_routes.py` |
| R-MCP-9 | `mcp/tests/test_routes.py` |
| R-MCP-10 | `mcp/tests/test_routes.py`, `mcp/tests/test_tools.py` |
| R-MCP-11 | `mcp/tests/test_routes.py` |
| R-MCP-12 | `mcp/tests/test_routes.py`, `mcp/tests/test_routes.py::test_r_mcp_12_token_never_sent` |
| R-MCP-13 | `mcp/tests/test_tools.py` |
| R-MCP-14 | `mcp/tests/test_tools.py`, `mcp/tests/test_tools.py::test_r_mcp_14_deposit_relayed` |
| R-MCP-15 | `mcp/tests/test_tools.py` |
| R-MCP-16 | `mcp/tests/test_tools.py`, `mcp/tests/test_tools.py::test_r_mcp_16_instructions` |
| R-MCP-17 | `mcp/tests/test_routes.py`, `mcp/tests/test_routes.py::test_r_mcp_17_routes_relayed` |
| R-MCP-18 | `mcp/tests/test_routes.py` |
| R-MCP-19 | `mcp/tests/test_routes.py`, `mcp/tests/test_routes.py::test_r_mcp_19_parameters_checked`, `mcp/tests/test_tools.py` |
| R-MCP-20 | `mcp/tests/test_routes.py`, `mcp/tests/test_tools.py` |
| R-MCP-21 | `mcp/tests/test_tools.py` |
| R-MCP-22 | `mcp/tests/test_routes.py`, `mcp/tests/test_routes.py::test_r_mcp_22_body_too_large` |
| R-MCP-23 | `mcp/tests/test_routes.py` |
| R-MCP-24 | `mcp/tests/test_tools.py` |
| R-MCP-25 | `mcp/tests/test_main.py`, `mcp/tests/test_main.py::test_r_mcp_25_address_in_use_exits_1`, `mcp/tests/test_main.py::test_r_mcp_25_check_config`, `mcp/tests/test_main.py::test_r_mcp_25_failed_start_is_an_error` et 3 autre(s) |
| R-MCP-26 | `mcp/tests/test_main.py::test_r_mcp_26_starts_without_the_service`, `mcp/tests/test_tools.py` |
| R-MCP-27 | `mcp/tests/test_routes.py`, `mcp/tests/test_routes.py::test_r_mcp_27_health` |
| R-MCP-28 | `mcp/tests/test_main.py`, `mcp/tests/test_main.py::test_r_mcp_28_journal_line` |
| R-MCP-29 | `mcp/tests/test_routes.py` |
| R-MCP-30 | `mcp/tests/test_architecture.py`, `mcp/tests/test_architecture.py::test_r_mcp_1_r_mcp_30_imports`, `mcp/tests/test_architecture.py::test_r_mcp_2_r_mcp_30_only_the_service_socket` |
| R-MCP-31 | `mcp/tests/test_routes.py`, `mcp/tests/test_tools.py` |
| R-MRG-1 | `service/tests/test_config_values.py::test_r_mrg_1_branch_prefixes_never_nested`, `service/tests/test_merge.py::test_r_mrg_1_branch_of_the_task`, `service/tests/test_merge_execute.py::test_r_mrg_1_stale_when_the_branch_moved_after_signing` |
| R-MRG-2 | `service/tests/test_merge.py::test_r_mrg_2_branch_moved` |
| R-MRG-3 | `service/tests/test_svn.py::test_svn_environment_and_arguments` |
| R-MRG-4 | `service/tests/test_merge.py::test_r_mrg_9_payload_of_a_merge` |
| R-MRG-5 | `service/tests/test_merge.py::test_t_mrg_1_property_conflict`, `service/tests/test_merge.py::test_t_mrg_1_text_conflict`, `service/tests/test_merge.py::test_t_mrg_1_tree_conflict` |
| R-MRG-6 | `service/tests/test_merge.py::test_r_mrg_6_nothing_to_merge` |
| R-MRG-7 | `service/tests/test_merge.py::test_r_mrg_7_diff_too_large` |
| R-MRG-8 | `service/tests/test_merge.py::test_r_mrg_8_working_copy_reused`, `service/tests/test_merge_units.py::test_r_mrg_8_copy_made_again_when_unusable` |
| R-MRG-9 | `service/tests/test_merge.py::test_r_mrg_9_payload_of_a_merge` |
| R-MRG-10 | `service/tests/test_merge_fresh.py::test_t_mrg_4_binary_replaced` |
| R-MRG-11 | `service/tests/test_merge_execute.py::test_t_mrg_3_trunk_moved_before_the_commit` |
| R-MRG-12 | `service/tests/test_merge_execute.py::test_r_mrg_12_commit_without_clear_answer`, `service/tests/test_merge_execute.py::test_r_mrg_12_first_fails_next_not_attempted` |
| R-MRG-13 | `service/tests/test_merge_execute.py::test_t_mrg_ok_committed_with_its_lines` |
| R-OPS-1 | `service/tests/test_main.py`, `service/tests/test_main.py::test_r_ops_1_check_config_valid`, `service/tests/test_main.py::test_r_ops_1_config_is_required`, `service/tests/test_main.py::test_r_ops_1_python_m` et 1 autre(s) |
| R-OPS-2 | `service/tests/test_main.py`, `service/tests/test_main.py::test_r_ops_2_bad_database_exits_1`, `service/tests/test_main.py::test_r_ops_2_invalid_config_exits_2`, `service/tests/test_main.py::test_r_ops_2_lock_held_exits_3` et 4 autre(s) |
| R-OPS-3 | `service/tests/test_agent_api.py::test_r_ops_3_health`, `service/tests/test_agent_api.py::test_r_ops_3_health_database_unusable`, `service/tests/test_agent_units.py::test_r_ops_3_probe_once_a_minute`, `service/tests/test_agent_units.py::test_r_ops_3_probe_stopped` |
| R-OPS-4 | `service/tests/test_repository.py::test_r_ops_4_only_svn_and_semaphore` |
| R-OPS-5 | `service/tests/test_config_values.py::test_r_ops_5_semaphore_url_invalid`, `service/tests/test_config_values.py::test_r_ops_5_semaphore_url_is_https` |
| R-PNG-1 | `cli/tests/test_ping.py::test_r_png_1_address` |
| R-PNG-2 | `cli/tests/test_ping.py::test_display` |
| R-PNG-3 | `cli/tests/test_ping.py::test_t_png_2_never_up`, `cli/tests/test_ping.py::test_t_png_2_stop_then_return` |
| R-PNG-4 | `cli/tests/test_ping.py::test_t_png_3_wait_unit` |
| R-PNG-5 | `cli/tests/test_ping.py::test_ping_command`, `cli/tests/test_ping.py::test_r_png_5_ctrl_c_shows_the_cursor_then_the_log` |
| R-PUB-1 | `cli/tests/test_publish.py::test_t_pub_1_pages_added_and_removed` |
| R-PUB-2 | `cli/tests/test_publish.py::test_t_pub_2_no_deployment_after_a_failure` |
| R-PUB-3 | `cli/tests/test_publish.py::test_t_pub_1_nothing_to_commit` |
| R-QUA-1 | `service/tests/test_repository.py::test_r_qua_1_first_failure_stops_everything` |
| R-QUA-2 | *règle de travail : doc/quality.md, revue du mainteneur* |
| R-QUA-3 | `service/tests/test_repository.py::test_r_qua_3_every_exception_says_why` |
| R-QUA-4 | `service/tests/test_repository.py::test_r_qua_4_checks_on_linux_and_freebsd`, `service/tests/test_repository.py::test_r_qua_4_chromium_end_to_end_on_linux` |
| R-QUA-5 | `service/tests/test_repository.py::test_r_qua_5_actions_pinned_and_read_only` |
| R-QUA-6 | `service/tests/test_repository.py::test_r_qua_6_packages_of_a_release`, `service/tests/test_repository.py::test_r_qua_6_release_from_a_tag_only` |
| R-REC-1 | `service/tests/test_merge_recovery.py`, `service/tests/test_recovery.py`, `service/tests/test_recovery.py::test_r_rec_1_pending`, `service/tests/test_recovery.py::test_r_rec_1_signed_300_s_ago_resumed` et 2 autre(s) |
| R-REC-2 | `service/tests/test_recovery.py`, `service/tests/test_run_execute.py::test_r_rec_2_task_of_another_user_ignored`, `service/tests/test_run_execute.py::test_r_rec_2_two_tasks_found` |
| R-REC-3 | `service/tests/test_merge_recovery.py::test_r_rec_3_commit_found`, `service/tests/test_merge_recovery.py::test_r_rec_3_commit_not_found`, `service/tests/test_merge_recovery.py::test_r_rec_3_commits_already_found_are_kept`, `service/tests/test_merge_recovery.py::test_r_rec_3_repository_no_longer_configured` et 1 autre(s) |
| R-REC-4 | `service/tests/test_merge_recovery.py::test_r_rec_4_commit_never_begun_is_not_made`, `service/tests/test_run_storage.py` |
| R-REC-5 | `service/tests/test_merge_recovery.py::test_r_rec_5_commit_too_long_is_cut`, `service/tests/test_merge_recovery.py::test_r_rec_5_commit_under_way_ends`, `service/tests/test_merge_recovery.py::test_r_rec_5_no_commit_begins_once_stopping`, `service/tests/test_run_execute.py::test_r_rec_5_stop_interrupts_follow_only` et 1 autre(s) |
| R-REQ-1 | `service/tests/test_merge.py::test_r_mrg_9_payload_of_a_merge`, `service/tests/test_run_prepare.py::test_t_sig_10_annex_a_payload_rebuilt` |
| R-REQ-2 | `service/tests/test_requests.py::test_r_req_2_set_pending_once`, `service/tests/test_storage.py::test_r_req_2_identity_frozen`, `service/tests/test_storage.py::test_r_req_2_payload_frozen` |
| R-REQ-3 | `service/tests/test_agent_api.py::test_r_req_3_same_payload_already_pending`, `service/tests/test_requests.py::test_r_req_3_other_deposit_is_new`, `service/tests/test_requests.py::test_r_req_3_same_deposit_after_preparation`, `service/tests/test_requests.py::test_r_req_3_same_deposit_while_preparing` et 1 autre(s) |
| R-REQ-4 | `service/tests/test_agent_api.py::test_r_req_4_too_many_pending`, `service/tests/test_requests.py::test_r_req_4_closed_requests_do_not_count`, `service/tests/test_requests.py::test_r_req_4_duplicate_still_answered_at_the_limit`, `service/tests/test_requests.py::test_r_req_4_too_many_pending` |
| R-REQ-5 | `service/tests/test_requests.py::test_r_req_5_creation_kept_in_events`, `service/tests/test_requests.py::test_r_req_5_deposit_is_preparing` |
| R-REQ-6 | `service/tests/test_requests.py::test_r_req_6_failure_is_kept` |
| R-REQ-7 | `service/tests/test_requests.py::test_r_req_7_set_pending` |
| R-RUN-1 | `service/tests/test_run_entry.py`, `service/tests/test_run_entry.py::test_r_run_1_malformed`, `service/tests/test_run_entry.py::test_r_run_1_unknown_field` |
| R-RUN-2 | `service/tests/test_run_entry.py`, `service/tests/test_run_entry.py::test_r_run_2_limits_reached_accepted` |
| R-RUN-3 | `service/tests/test_run_prepare.py::test_r_run_3_denied` |
| R-RUN-4 | `service/tests/test_run_prepare.py::test_t_run_4_override_not_allowed` |
| R-RUN-5 | `service/tests/test_run_execute.py` |
| R-RUN-6 | `service/tests/test_run_execute.py::test_r_run_6_empty_options_left_out` |
| R-RUN-7 | `service/tests/test_run_execute.py::test_t_run_6_answer_lost_no_task`, `service/tests/test_run_execute.py::test_t_run_6_answer_lost_task_created` |
| R-RUN-8 | `service/tests/test_run_execute.py::test_t_run_6_answer_lost_no_task`, `service/tests/test_run_execute.py::test_t_run_6_answer_lost_task_created` |
| R-RUN-9 | `service/tests/test_run_execute.py::test_r_run_9_rejected` |
| R-RUN-10 | `service/tests/test_pages.py::test_r_run_10_r_sta_4_result_shown`, `service/tests/test_run_execute.py::test_r_run_10_revision_mismatch` |
| R-RUN-11 | `service/tests/test_run_execute.py::test_r_run_11_follow_too_long` |
| R-RUN-12 | `service/tests/test_run_prepare.py::test_r_run_12_request_wins_when_not_empty`, `service/tests/test_run_prepare.py::test_r_run_12_unknown_task_params_kept` |
| R-RUN-13 | `service/tests/test_run_prepare.py::test_t_run_10_other_app` |
| R-RUN-14 | `service/tests/test_run_prepare.py::test_r_run_14_digest_fields_only`, `service/tests/test_run_prepare.py::test_r_run_14_secrets_sorted` |
| R-RUN-15 | `service/tests/test_run_prepare.py::test_t_run_12_inventory_of_another_repository`, `service/tests/test_run_prepare.py::test_t_run_12_template_of_another_repository` |
| R-RUN-16 | *limite connue, sans comportement à tester* |
| R-SES-1 | `service/tests/test_login.py`, `service/tests/test_login.py::test_r_ses_1_challenge_used_once`, `service/tests/test_login.py::test_r_ses_1_login_opens_a_session`, `service/tests/test_signature.py::test_r_ses_1_nonce_length_checked` |
| R-SES-2 | `service/tests/test_approval.py::test_r_ses_2_reject`, `service/tests/test_approval.py::test_r_ses_2_reject_without_comment_and_twice`, `service/tests/test_web.py::test_r_ses_2_reject_comment_checked`, `service/tests/test_web.py::test_r_ses_2_reject_with_session` |
| R-SES-3 | `service/tests/test_login.py`, `service/tests/test_login.py::test_r_ses_3_malformed_cookie`, `service/tests/test_login.py::test_r_ses_3_session_expires_and_closes`, `service/tests/test_web.py::test_r_ses_3_login_sets_the_cookie` |
| R-SES-4 | `service/tests/test_web.py::test_r_ses_4_content_type` |
| R-SES-5 | `service/tests/test_web.py::test_r_ses_5_approval_failures_per_session`, `service/tests/test_web.py::test_r_ses_5_block_lasts_60_seconds`, `service/tests/test_web_units.py::test_r_ses_5_old_failures_forgotten` |
| R-SES-6 | `service/tests/test_web.py::test_r_ses_6_client_address`, `service/tests/test_web_units.py::test_r_ses_6_client_address_checked_again`, `service/tests/test_web_units.py::test_r_ses_6_client_address_normalised` |
| R-SES-7 | `service/tests/test_login.py`, `service/tests/test_login.py::test_r_ses_7_challenge_bound_to_the_address`, `service/tests/test_login.py::test_r_ses_7_twenty_challenges_per_address` |
| R-SIG-1 | `service/tests/test_signature.py`, `service/tests/test_signature.py::test_r_sig_1_lengths_checked`, `service/tests/test_signature.py::test_r_sig_1_nonce_is_fresh` |
| R-SIG-2 | `service/tests/test_approval.py`, `service/tests/test_approval.py::test_r_sig_2_challenge_consumed_by_a_failed_attempt`, `service/tests/test_approval.py::test_r_sig_2_challenge_of_another_session`, `service/tests/test_approval.py::test_r_sig_2_challenge_only_while_pending` |
| R-SIG-3 | `service/tests/test_approval.py::test_r_sig_3_payload_shown_differs`, `service/tests/test_assertion.py::test_r_sig_5_3_type`, `service/tests/test_web.py::test_r_sig_3_payload_mismatch` |
| R-SIG-4 | `service/tests/test_approval.py::test_r_sig_4_options`, `service/tests/test_assertion.py::test_r_sig_5_4_challenge` |
| R-SIG-5 | `service/tests/test_approval.py::test_r_sig_5_12_challenge_of_another_payload`, `service/tests/test_approval.py::test_r_sig_5_approved`, `service/tests/test_approval.py::test_r_sig_5_unreadable_client_data_consumes`, `service/tests/test_assertion.py` et 10 autre(s) |
| R-SIG-6 | `service/tests/test_approval.py::test_t_sig_9_two_simultaneous_approvals` |
| R-SIG-7 | `service/tests/test_approval.py::test_r_sig_5_approved`, `service/tests/test_assertion.py::test_r_sig_5_7_rp_id` |
| R-SIG-8 | `service/tests/test_assertion.py::test_r_sig_5_9_algorithm`, `service/tests/test_assertion.py::test_t_sig_4_cross_origin_absent_accepted` |
| R-STA-1 | `service/tests/test_storage.py::test_r_sta_1_pending_needs_a_payload` |
| R-STA-2 | `service/tests/test_requests.py::test_r_sta_2_own_operations`, `service/tests/test_requests.py::test_r_sta_2_transition_from_another_state`, `service/tests/test_requests.py::test_r_sta_2_two_connections`, `service/tests/test_requests.py::test_r_sta_2_unknown_request` |
| R-STA-3 | `service/tests/test_agent_api.py::test_r_sta_3_expired_when_read`, `service/tests/test_approval.py::test_r_sta_3_reject_after_expiry`, `service/tests/test_requests.py::test_r_sta_3_expire_due`, `service/tests/test_requests.py::test_r_sta_3_no_change_once_expired` |
| R-STA-4 | `service/tests/test_pages.py::test_r_run_10_r_sta_4_result_shown`, `service/tests/test_pages.py::test_r_sta_4_unknown_merge_says_how_to_check` |
| R-UI-1 | `service/tests/test_pages.py::test_r_ui_1_all_means_whole_inventory`, `service/tests/test_pages.py::test_r_ui_1_merge_detail`, `service/tests/test_pages.py::test_r_ui_1_run_detail`, `service/tests/test_pages.py::test_r_ui_1_run_whole_inventory_real_and_arguments` et 2 autre(s) |
| R-UI-2 | `service/tests/test_pages.py::test_t_ui_1_data_shown_as_text` |
| R-UI-3 | `service/tests/test_pages.py::test_r_ui_3_tab_and_newline_kept` |
| R-UI-4 | `service/tests/test_pages.py::test_r_ui_4_diff_not_that_of_the_payload`, `service/tests/test_web_units.py::test_r_ui_4_attention_points_of_a_merge`, `service/tests/test_web_units.py::test_r_ui_4_every_mergeinfo_folded_and_nothing_else` |
| R-UI-5 | `service/tests/test_pages.py::test_r_ui_1_run_detail` |
| R-UI-6 | `service/tests/test_merge_fresh.py`, `service/tests/test_merge_fresh.py::test_r_ui_6_merge_unchanged_stays_pending`, `service/tests/test_pages.py::test_r_ui_6_freshness_only_for_pending`, `service/tests/test_run_execute.py::test_r_ui_6_refresh_moves_pending_to_stale` et 1 autre(s) |
| R-UI-7 | `service/tests/test_web.py::test_r_ui_7_static_files` |
| R-UI-8 | `service/tests/test_pages.py::test_r_ui_8_pages_need_a_session` |
| R-UPD-1 | `cli/tests/test_update.py::test_t_upd_1_nothing_installed_nor_committed` |
| R-UPD-2 | `cli/tests/test_update.py::test_t_upd_1_nothing_installed_nor_committed` |
| R-UPD-3 | `cli/tests/test_update.py::test_t_upd_1_nothing_installed_nor_committed` |
| R-UPD-4 | `cli/tests/test_update.py::test_update_token_only_to_the_api` |
| R-UPD-5 | `cli/tests/test_update.py::test_r_upd_5_no_commit_uses_a_checked_copy` |
| R-UPD-6 | `cli/tests/test_update.py::test_update_complete` |
| R-WRK-1 | `cli/tests/test_work.py::test_t_wrk_1_start_twice_then_one_more_repo` |
| R-WRK-2 | `cli/tests/test_work.py::test_t_wrk_1_start_twice_then_one_more_repo`, `cli/tests/test_work.py::test_unknown_repository` |
| R-WRK-3 | `cli/tests/test_work.py::test_t_wrk_1_start_twice_then_one_more_repo` |
| R-WRK-4 | `cli/tests/test_work.py::test_r_wrk_4_trunk_folder_inside_the_branch` |
| R-WRK-5 | `cli/tests/test_work.py::test_r_wrk_5_externals_ignored` |
| R-WRK-6 | `cli/tests/test_work.py::test_t_wrk_2_folder_linked_elsewhere` |
| R-WRK-7 | `cli/tests/test_work.py::test_r_wrk_7_done_task_refused` |
| R-WRK-8 | `cli/tests/test_work.py::test_t_wrk_3_diff_after_trunk_advanced` |
| R-WRK-9 | `cli/tests/test_work.py::test_t_wrk_4_conflict_in_diff_and_sync` |
| R-WRK-10 | `cli/tests/test_work.py::test_t_wrk_3_diff_after_trunk_advanced` |
| R-WRK-11 | `cli/tests/test_work.py::test_r_wrk_11_sync_refuses_local_changes` |
| R-WRK-12 | `cli/tests/test_work.py::test_t_wrk_4_conflict_in_diff_and_sync` |
| R-WRK-13 | `cli/tests/test_work.py::test_t_wrk_5_drop_refused_nothing_removed` |
| R-WRK-14 | `cli/tests/test_work.py::test_t_wrk_6_drop_after_merge`, `cli/tests/test_work.py::test_t_wrk_6_drop_after_merge_and_sync` |
| R-WRK-15 | `cli/tests/test_work.py::test_r_wrk_15_drop_force` |
| R-WRK-16 | `cli/tests/test_work.py::test_r_wrk_16_drop_folder_linked_elsewhere`, `cli/tests/test_work.py::test_r_wrk_16_drop_task_folder_linked` |
| R-WRK-17 | `cli/tests/test_work.py::test_r_cli_15_work_help_in_french`, `cli/tests/test_work.py::test_t_wrk_6_drop_after_merge` |
| R-WRK-18 | `cli/tests/test_mcp_client.py`, `cli/tests/test_work.py::test_r_wrk_18_list_with_requests` |
