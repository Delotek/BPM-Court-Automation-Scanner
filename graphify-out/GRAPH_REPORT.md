# BPM Court AutoScan — Knowledge Graph Report

Generated: 2026-12-30 20:13:02

## Overview

- **Nodes:** 2785
- **Edges:** 6575
- **Connected Components:** 23
- **Largest Component:** 2507 nodes
- **Average Degree:** 4.7
- **Communities:** 154

## God Nodes (Top 10 by Degree)

These are the most connected nodes in the graph, representing central concepts and modules:

126. **CollectTab**
    - ID: `bpm_court_autoscan_gui_collect_tab_collecttab`
    - Degree: 126

109. **test_ny_ad2_adapter.py**
    - ID: `tests_test_ny_ad2_adapter`
    - Degree: 109

 83. **NYAD2Adapter**
    - ID: `bpm_court_autoscan_ny_ad2_nyad2adapter`
    - Degree: 83

 76. **MainWindow**
    - ID: `bpm_court_autoscan_gui_main_window_mainwindow`
    - Degree: 76

 69. **AutoProcessTab**
    - ID: `bpm_court_autoscan_gui_auto_process_tab_autoprocesstab`
    - Degree: 69

 65. **pathlib**
    - ID: `pathlib`
    - Degree: 65

 64. **collect_tab.py**
    - ID: `bpm_court_autoscan_gui_collect_tab`
    - Degree: 64

 63. **lexis_dup_check.py**
    - ID: `bpm_court_autoscan_include_exclude_process_lexis_dup_check`
    - Degree: 63

 61. **rules_engine.py**
    - ID: `bpm_court_autoscan_include_exclude_process_rules_engine`
    - Degree: 61

 59. **worker.py**
    - ID: `bpm_court_autoscan_gui_worker`
    - Degree: 59

## Community Structure

The graph contains 154 communities (modules or tightly-coupled groups).

### Largest Communities

**Community 0** (87 nodes)
  Sample members: `bpm_court_autoscan_include_exclude_process_attachment_scanner_detect_westlaw_page`, `bpm_court_autoscan_include_exclude_process_batch_scanner`, `bpm_court_autoscan_include_exclude_process_batch_scanner_flatten_path`, `bpm_court_autoscan_include_exclude_process_batch_scanner_is_strippable_name`, `bpm_court_autoscan_include_exclude_process_batch_scanner_next_available`

**Community 1** (69 nodes)
  Sample members: `bpm_court_autoscan_courts_ohio_county_montgomery_download`, `bpm_court_autoscan_courts_ohio_county_montgomery_download_classify_target_document`, `bpm_court_autoscan_courts_ohio_county_montgomery_download_close_extra_pages`, `bpm_court_autoscan_courts_ohio_county_montgomery_download_collect_target_documents`, `bpm_court_autoscan_courts_ohio_county_montgomery_download_configure_download_behavior`

**Community 2** (65 nodes)
  Sample members: `tests_test_browser_session`, `tests_test_browser_session_clean_registry`, `tests_test_browser_session_fakebrowser`, `tests_test_browser_session_fakebrowser_close`, `tests_test_browser_session_fakebrowser_init`

**Community 3** (59 nodes)
  Sample members: `bpm_court_autoscan_gui_collect_tab_collecttab`, `bpm_court_autoscan_gui_collect_tab_collecttab_append_log`, `bpm_court_autoscan_gui_collect_tab_collecttab_append_worker_log`, `bpm_court_autoscan_gui_collect_tab_collecttab_can_start_scan`, `bpm_court_autoscan_gui_collect_tab_collecttab_clear_connection`

**Community 4** (55 nodes)
  Sample members: `argparse`, `base64`, `binascii`, `bpm_court_autoscan_cli`, `bpm_court_autoscan_cli_apply_settings_to_config`

**Community 5** (53 nodes)
  Sample members: `bpm_court_autoscan_gui_accuracy_tab`, `bpm_court_autoscan_gui_accuracy_tab_rationale_1`, `bpm_court_autoscan_gui_auto_process_tab`, `bpm_court_autoscan_gui_auto_process_tab_rationale_1`, `bpm_court_autoscan_gui_collect_tab`

**Community 6** (51 nodes)
  Sample members: `bpm_court_autoscan_include_exclude_process_rules_engine`, `bpm_court_autoscan_include_exclude_process_rules_engine_block_text_matches`, `bpm_court_autoscan_include_exclude_process_rules_engine_check_page_number_gaps`, `bpm_court_autoscan_include_exclude_process_rules_engine_decision_rank`, `bpm_court_autoscan_include_exclude_process_rules_engine_detect_a6_appendix_first_page`

**Community 7** (49 nodes)
  Sample members: `tests_test_rules_engine_merge`, `tests_test_rules_engine_merge_engine`, `tests_test_rules_engine_merge_rationale_1`, `tests_test_rules_engine_merge_test_c9_bank_name_not_account_number`, `tests_test_rules_engine_merge_test_c9_blank_account_field_not_flagged`

**Community 8** (48 nodes)
  Sample members: `tests_test_ny_ad2_adapter_fakedownload_init`, `tests_test_ny_ad2_adapter_fakedownloadpage_init`, `tests_test_ny_ad2_adapter_fakeelement_init`, `tests_test_ny_ad2_adapter_fakepage_init`, `tests_test_ny_ad2_adapter_nyscef_adapter`

**Community 9** (45 nodes)
  Sample members: `bpm_court_autoscan_human_verification`, `bpm_court_autoscan_human_verification_humanverificationhandler`, `bpm_court_autoscan_human_verification_humanverificationhandler_events`, `bpm_court_autoscan_human_verification_humanverificationhandler_handle`, `bpm_court_autoscan_human_verification_humanverificationhandler_init`

**Community 10** (44 nodes)
  Sample members: `bpm_court_autoscan_collect_rationale_327`, `bpm_court_autoscan_collect_scan_month`, `bpm_court_autoscan_ny_ad2_humanverificationrequired`, `bpm_court_autoscan_ny_ad2_humanverificationrequired_init`, `bpm_court_autoscan_ny_ad2_rationale_77`

**Community 11** (44 nodes)
  Sample members: `bpm_court_autoscan_gui_worker_make_fetch_months_worker_discover_month_links_inline`, `bpm_court_autoscan_ny_ad2_nyad2adapter_close`, `bpm_court_autoscan_ny_ad2_nyad2adapter_init`, `bpm_court_autoscan_ny_ad2_nyad2adapter_navigate_new_tab`, `bpm_court_autoscan_ny_ad2_nyad2adapter_open`

**Community 12** (42 nodes)
  Sample members: `bpm_court_autoscan_gui_collect_tab_collecttab_current_month_key`, `bpm_court_autoscan_gui_collect_tab_collecttab_on_month_changed`, `bpm_court_autoscan_gui_collect_tab_collecttab_on_months_loaded`, `bpm_court_autoscan_gui_collect_tab_collecttab_selected_handdowns`, `bpm_court_autoscan_gui_collect_tab_collecttab_start_scan`

**Community 13** (40 nodes)
  Sample members: `bpm_court_autoscan_compare`, `bpm_court_autoscan_compare_accuracyreport`, `bpm_court_autoscan_compare_compare_manual_to_state`, `bpm_court_autoscan_compare_is_positive`, `bpm_court_autoscan_compare_load_manual_results_csv`

**Community 14** (40 nodes)
  Sample members: `bpm_court_autoscan_motion_list`, `bpm_court_autoscan_motion_list_format_month_label`, `bpm_court_autoscan_motion_list_handdown`, `bpm_court_autoscan_motion_list_monthoption`, `bpm_court_autoscan_motion_list_monthoption_month_key`

## Graph Statistics

- **Isolated nodes:** 4
- **Min degree:** 0
- **Max degree:** 126
- **Graph density:** 0.001696

## Files Analyzed

Nodes extracted from:

- **code:** 109 files
  - ``
  - `%TEMP%/recon_lexis_11.py`
  - `bpm_court_autoscan/__init__.py`
  - ... and 106 more

- **concept:** 45 files
  - ``
  - `D:/Projects/bpm_court_autoscan/.clinerules/project-sync.md`
  - `D:/Projects/bpm_court_autoscan/.github/copilot-instructions.md`
  - ... and 42 more

- **document:** 39 files
  - `D:/Projects/bpm_court_autoscan/.clinerules/project-sync.md`
  - `D:/Projects/bpm_court_autoscan/.github/copilot-instructions.md`
  - `D:/Projects/bpm_court_autoscan/AGENTS.md`
  - ... and 36 more

- **image:** 2 files
  - `D:/Projects/bpm_court_autoscan/assets/app_icon.png`
  - `D:/Projects/bpm_court_autoscan/oh_verify_screenshot.png`
- **paper:** 6 files
  - `D:/Projects/bpm_court_autoscan/d.pdf`
  - `D:/Projects/bpm_court_autoscan/docs/workflow_guide/BPM Court AutoScan – Complete GitHub & Release Guide.pdf`
  - `D:/Projects/bpm_court_autoscan/docs/workflow_guide/BPM Court AutoScan – GUI Widget Map.pdf`
  - ... and 3 more

- **rationale:** 96 files
  - `%TEMP%/recon_lexis_11.py`
  - `bpm_court_autoscan/__init__.py`
  - `bpm_court_autoscan/app.py`
  - ... and 93 more


---

*Generated by graphify knowledge graph pipeline*
