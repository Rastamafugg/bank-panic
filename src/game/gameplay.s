        pragma nodollarlocal,6809
        include "dp.inc"
        setdp $00
        org $E000
; Scoped page $34. All returns go to fixed resident trampolines.
game_init
        jmp game_initialize
        ifndef PHASE5
        include "game_colors.s"
        endc
game_update
        jmp game_tick

game_initialize
        lbsr p3_build_shutter_spans
        ifndef PHASE5
        lbsr game_initialize_color_copy
        endc
        ldx #GAME_STATE
        clra
p3_init_clear
        sta ,x+
        cmpx #$0900
        blo p3_init_clear
        lda #3
        sta GAME_LIVES
        lda #1
        sta GAME_ROUND
        sta GAME_DIFFICULTY
        lda #$FF
        sta AUDIO_PENDING_MUSIC
        sta AUDIO_PENDING_SFX
        sta HUD3_EASY_CACHE_A
        sta HUD3_EASY_CACHE_B
        ldx #HUD3_SIDE_CACHE_A
        ldb #16
p3_side_cache_clear
        sta ,x+
        decb
        bne p3_side_cache_clear
        ldx #HUD3_FAIR_CACHE_A
        ldb #8
p3_fair_cache_clear
        sta ,x+
        decb
        bne p3_fair_cache_clear
        ldx #HUD3_CACHE_A
p3_cache_clear
        sta ,x+
        cmpx #SPRITE_ROW_BUFFER
        blo p3_cache_clear
        clr INPUT_MOVE_PENDING
        clr P3_HUD_CURSOR
        lbsr game_reset_round
        ifdef VISITOR_TEST_BOOT
        lbra p3_vtest_enter
        else
        lda #6
        lbra game_screen
        endc

game_reset_round
        clr THEFT_FLASH_ACTIVE
        clr DOOR_IMPACT_ACTIVE
        ldy #THEFT_FLASH_TIMER
        ldb #12
p3_clear_theft
        clr ,y+
        decb
        bne p3_clear_theft
        clr INPUT_MOVE_PENDING
        clr DOOR_OPEN_COOLDOWN
        clr P3_SCROLL_LOCKED
        clr ROUND_CLEAR_PENDING
        clr FAILURE_REASON
        clr FIRING_DOOR
        clr DEPOSITED_DOORS
        clr TOTAL_DEPOSITS
        clr ROBBER_OUTCOMES
        clr BOMB_THRESHOLD_INDEX
        clr THEFT_THRESHOLD_INDEX
        clr POSTER_THRESHOLD_INDEX
        ldy #RED_POSTER_QUEUE
        ldb #8
p3_reset_poster
        clr ,y+
        decb
        bne p3_reset_poster
        clr BOMB_ANIM_TICK
        clr BOMB_ANIM_STEP
        lda #255
        sta BOMB_CACHE_STEP
        clr PEEK_THRESHOLD_INDEX
        clr REACTION_COUNT
        lda #$FF
        sta REACTION_DISPLAY
        clr TIME_DIVIDER
        ldd #0
        std REACTION_SUM
        std BOMB_FUSE
        clr BOMB_DOOR
        lda #56
        sta TIME_UNITS
        clr DOOR_INDEX
        ldx #DOOR_STATE
p3_reset_door
        ; Byte 23 is the transient muzzle/gap marker; byte 18 remains the
        ; encounter serial consumed by the deterministic visitor schedule.
        clr 23,x
        pshs x
        ldb #20
p3_reset_bytes
        clr ,x+
        decb
        bne p3_reset_bytes
        puls x
        lda DOOR_INDEX
        adda #1
        sta 0,x
        ; Script initial delays are independent multiples of the divider.
        lda DOOR_INDEX
        inca
        sta 2,x
        lda #96
        ldb GAME_DIFFICULTY
        cmpb #7
        blo p3_reset_divider
        lda #90
p3_reset_divider
        sta 3,x
        lda DOOR_INDEX
        anda #7
        sta 9,x
        lda DOOR_INDEX
p3_mod3
        cmpa #3
        blo p3_family
        suba #3
        bra p3_mod3
p3_family
        sta 8,x
        sta 10,x
        lbsr p3_schedule
        lda #2
        sta 12,x
        leax DOOR_STATE_BYTES,x
        inc DOOR_INDEX
        lda DOOR_INDEX
        cmpa #12
        blo p3_reset_door
        rts

; GAME_STATE: 0 play, 1 start, 2 clear, 3 EXTRA, 4 hit, 5 over.
game_screen
        sta GAME_STATE
        clr HERO_PATCH_PTR
        clr HERO_PATCH_PTR+1
        clr HERO_STAGE
        clr HIT_STAGE
        clr HIT_CACHE_A
        clr HIT_CACHE_B
        clr LIFECYCLE_PAINT
        clr GAMEOVER_UNROLLED
        clr GAMEOVER_TICK
        clr GAMEOVER_STEP
        clr GAMEOVER_COLOR
        clr GAMEOVER_CACHE_A
        clr GAMEOVER_CACHE_B
        ldd #0
        std LIFECYCLE_TILE
        lda #70
        sta LIFECYCLE_TIMER
        clrb
        stb LIFECYCLE_TIMER+1
        lda GAME_STATE
        cmpa #6
        bne p3_screen_not_hero
        lda #14
        sta LIFECYCLE_TIMER
        ifdef PHASE5
        lda #15
        lbra game_sfx
        else
        rts
        endc
p3_screen_not_hero
        cmpa #4
        bne p3_screen_music
        lda FAILURE_REASON
        cmpa #3
        bne p3_screen_hit_sound
        lda #70
        sta LIFECYCLE_TIMER
        lda #12
        lbra game_sfx
p3_screen_hit_sound
        ifdef PHASE5
        lda FAILURE_REASON
        cmpa #2
        beq p5_keep_failure
        cmpa #1
        beq p5_keep_failure
        lda #$FE
        lbsr game_music
p5_keep_failure
        endc
        lda #14
        sta LIFECYCLE_TIMER
        lda #6
        lbra game_sfx
p3_screen_music
        cmpa #5
        bne p3_screen_round_music
        lda #3
        lbra game_music
p3_screen_round_music
        cmpa #1
        beq p3_screen_start_music
        lda #2
p3_screen_start_music
        lbra game_music

game_music
        sta AUDIO_PENDING_MUSIC
        inc AUDIO_MUSIC_SEQUENCE
        rts
game_sfx
        ifdef PHASE5
        cmpa #13
        bne p5_event
        sta AUDIO_ALARM
p5_event
        cmpa #5
        bne p5_request
        sta AUDIO_EVENT
p5_request
        endc
        sta AUDIO_PENDING_SFX
        inc AUDIO_SFX_SEQUENCE
        rts

game_tick
        ldd GAME_TICK
        addd #1
        std GAME_TICK
        tst TELLER_TIMER
        beq p3_teller_timer_done
        dec TELLER_TIMER
p3_teller_timer_done
        lbsr p3_poll_test_key
        lbcs game_return
        tst GAME_STATE
        lbeq game_active
        ; Painting both owners precedes the visible hold countdown.
        lda LIFECYCLE_PAINT
        cmpa #2
        lblo game_return
        lda GAME_STATE
        cmpa #5
        bne p3_screen_timer
        lda GAMEOVER_UNROLLED
        cmpa #2
        lbeq p3_wait_start
        lda GAMEOVER_STEP
        cmpa #6
        lblo game_return
        lbra p3_wait_start
p3_screen_timer
        lda LIFECYCLE_TIMER
        beq p3_screen_finished
        dec LIFECYCLE_TIMER
        rts
p3_screen_finished
        lda GAME_STATE
        cmpa #6
        lbeq p3_hero_next
        lda GAME_STATE
        cmpa #4
        bne p3_screen_finished_regular
        lda FAILURE_REASON
        cmpa #3
        beq p3_screen_finished_regular
        lda HIT_STAGE
        cmpa #3
        bhs p3_screen_finished_regular
        inc HIT_STAGE
        clr HIT_CACHE_A
        clr HIT_CACHE_B
        clr LIFECYCLE_PAINT
        ldd #0
        std LIFECYCLE_TILE
        ldd #256
        std LIFECYCLE_TILE
        lda #14
        ldb HIT_STAGE
        cmpb #1
        beq p3_hit_stage_timer
        lda #4
        cmpb #2
        beq p3_hit_stage_timer
        lda #48
p3_hit_stage_timer
        sta LIFECYCLE_TIMER
        rts
p3_screen_finished_regular
        lda GAME_STATE
        cmpa #5
        beq p3_wait_start
        cmpa #4
        beq p3_hit_end
        cmpa #1
        lbeq p3_begin_play
        cmpa #3
        bne p3_advance_round
        inc GAME_LIVES
        clr EXTRA_COUNT
        ldd #20000
        lbsr game_add_score
        lda #20
        lbsr game_sfx
p3_advance_round
        inc GAME_ROUND
        inc GAME_DIFFICULTY
        lda GAME_DIFFICULTY
        cmpa #16
        bls p3_next_round
        lda #1
        sta GAME_DIFFICULTY
p3_next_round
        lbsr game_reset_round
        lda #1
        lbra game_screen
p3_hit_end
        tst VISITOR_TEST_MODE
        beq p3_hit_normal
        clr FAILURE_REASON
        inc VISITOR_TEST_INDEX
        lda VISITOR_TEST_INDEX
        cmpa #PHASE3_VTEST_COUNT
        blo p3_hit_test_next
        clr VISITOR_TEST_INDEX
p3_hit_test_next
        clr VISITOR_TEST_PHASE
        clr VISITOR_TEST_WAIT
        ldx #DOOR_STATE+7*DOOR_STATE_BYTES
        lbsr p3_clear_bomb_door
        lbra p3_begin_play
p3_hit_normal
        dec GAME_LIVES
        bne p3_next_round
        ifdef PHASE6
        clr P6_RANK
        tst P6_DEMO
        bne p6_skip_score
        lbsr game_high_scores
p6_skip_score
        else
        lbsr game_high_scores
        endc
        lda #5
        lbsr game_screen
        lda #3
        lbra game_music
p3_wait_start
        lda GAMEOVER_UNROLLED
        cmpa #2
        bne p3_wait_start_input
        tst GAMEOVER_STEP
        lbne game_return
        ifdef PHASE6
        rts
        else
        bra p3_new_game
        endc
p3_wait_start_input
        lda INPUT_EDGE
        bita #$20
        lbeq game_return
        lda #2
        sta GAMEOVER_UNROLLED
        clr GAMEOVER_TICK
        rts
p3_new_game
        ldx #SCORE_DIGITS
        ldb #7
p3_new_score
        clr ,x+
        decb
        bne p3_new_score
        clr EXTRA_COUNT
        clr LIFE_THRESHOLD_INDEX
        ifdef PHASE6
        rts
        else
        lda #3
        sta GAME_LIVES
        lda #1
        sta GAME_ROUND
        sta GAME_DIFFICULTY
        lbsr game_reset_round
        lda #6
        lbra game_screen
        endc
p3_hero_next
        inc HERO_STAGE
        lda HERO_STAGE
        cmpa #5
        blo p3_hero_patch
        lda #1
        lbra game_screen
p3_hero_patch
        clr LIFECYCLE_PAINT
        ldd #192
        std LIFECYCLE_TILE
        lda #8
        ldb HERO_STAGE
        cmpb #4
        bne p3_hero_timer
        lda #36
p3_hero_timer
        sta LIFECYCLE_TIMER
        rts
p3_begin_play
        clr GAME_STATE
        ; Resident restores authored chrome and hallway in bounded passes.
        lda #3
        sta LIFECYCLE_PAINT
        clr COMP_STAGE
        clr INPUT_ACTION_PENDING
        clra
        lbra game_music

game_active
        lbsr p3_compute_scroll_lock
        tst DOOR_OPEN_COOLDOWN
        beq p3_active_cooldown_done
        dec DOOR_OPEN_COOLDOWN
p3_active_cooldown_done
        lda FIRING_DOOR
        lbeq p3_active_normal
        deca
        sta DOOR_INDEX
        ldb #24
        mul
        ldx #DOOR_STATE
        leax d,x
        dec 6,x
        beq p3_firing_finished
        inc 5,x
        lda 5,x
        cmpa #6
        blo p3_firing_return
        clr 5,x
        lda 23,x
        eora #1
        sta 23,x
p3_firing_return
        clr INPUT_ACTION_PENDING
        tst VISITOR_TEST_MODE
        lbne p3_vtest_tick
        rts
p3_firing_finished
        clr FIRING_DOOR
        tst VISITOR_TEST_MODE
        beq p3_firing_lose
        lda #3
        sta 1,x
        clr 5,x
        lda #7
        sta 15,x
        lbsr p3_queue_shutter
        lda #4
        sta 6,x
        lbra p3_vtest_tick
p3_firing_lose
        lbra game_lose_life
p3_active_normal
        tst ROUND_CLEAR_PENDING
        beq p3_not_celebrating
        dec ROUND_CLEAR_PENDING
        lbne game_return
        lbsr game_round_bonus
        lda #2
        lbsr game_screen
        lda #2
        lbra game_music
p3_not_celebrating
        tst ANIMATION_FREEZE
        lbne game_return
        lbsr game_actions
        tst GAME_STATE
        lbne game_return
        tst VISITOR_TEST_MODE
        beq p3_time_check_easy
        lda #56
        sta TIME_UNITS
        clr TIME_DIVIDER
        bra p3_bomb_tick
p3_time_check_easy
        tst EASY_MODE_OPT
        beq p3_time_increment
        lda GAME_TICK+1
        bita #1
        bne p3_bomb_tick
p3_time_increment
        inc TIME_DIVIDER
        lda TIME_DIVIDER
        cmpa #128
        blo p3_bomb_tick
        clr TIME_DIVIDER
        dec TIME_UNITS
        bne p3_low_time
        lbra game_lose_life
p3_low_time
        lda TIME_UNITS
        cmpa #14
        bhs p3_bomb_tick
        lda #13
        lbsr game_sfx
p3_bomb_tick
        tst BOMB_DOOR
        beq p3_door_ticks
        ldd BOMB_FUSE
        subd #1
        std BOMB_FUSE
        bne p3_door_ticks
p3_bomb_timeout_kill
        lda BOMB_DOOR
        deca
        ldb #DOOR_STATE_BYTES
        mul
        ldx #DOOR_STATE
        leax d,x
        lbsr p3_clear_bomb_door
        clr BOMB_DOOR
        lda #3
        sta FAILURE_REASON
        lda #12
        lbsr game_sfx
        ifdef PHASE6
        tst P6_DEMO
        lbne game_return
        endc
        ; Bomb expiry also presents its full cutscene in Visitor Test Mode.
        lda #4
        lbra game_screen
p3_clear_bomb_door
        clr 1,x
        clr 4,x
        clr 15,x
        clr 16,x
        clr 23,x
        rts
p3_door_ticks
        tst DOOR_IMPACT_ACTIVE
        beq p3_impact_ticks_done
        dec DOOR_IMPACT_ACTIVE
        ; Boundary VBLANKs can change visibility before the next decay.
        ldx #DOOR_STATE
        ldb #12
p3_impact_door
        tst 23,x
        beq p3_impact_done
        lda 1,x
        beq p3_impact_tick
        cmpa #4
        bne p3_impact_done
p3_impact_tick
        dec 23,x
        beq p3_impact_clear
        tst SCROLL_REMAINING
        beq p3_impact_done
p3_impact_clear
        clr 23,x
        clr 4,x
        clr 15,x
p3_impact_done
        leax DOOR_STATE_BYTES,x
        cmpx #DOOR_STATE+12*DOOR_STATE_BYTES
        blo p3_impact_no_wrap
        ldx #DOOR_STATE
p3_impact_no_wrap
        decb
        bne p3_impact_door
p3_impact_ticks_done
        tst THEFT_FLASH_ACTIVE
        beq p3_flash_ticks_done
        dec THEFT_FLASH_ACTIVE
        ldy #THEFT_FLASH_TIMER
        ldb #12
p3_flash_tick
        tst ,y
        beq p3_flash_tick_next
        dec ,y
p3_flash_tick_next
        leay 1,y
        decb
        bne p3_flash_tick
p3_flash_ticks_done
        clr DOOR_INDEX
        ldx #DOOR_STATE
        clrb
p3_door_tick
        tst 22,x
        beq p3_fast_drop_done
        dec 22,x
p3_fast_drop_done
        lda 1,x
        bne p3_fast_active
        tst VISITOR_TEST_MODE
        bne p3_fast_idle_next
        dec 3,x
        beq p3_fast_script_reload
p3_fast_idle_next
        ; Idle doors need no pointer/index stores or reloads per update.
        leax DOOR_STATE_BYTES,x
        incb
        cmpb #12
        blo p3_door_tick
        lbra p3_tick_done_checks
p3_fast_script_reload
        stb DOOR_INDEX
        stx DOOR_PTR
        lbra p3_script_reload_start
p3_fast_active
        stb DOOR_INDEX
        stx DOOR_PTR
        cmpa #6
        lbeq p3_bomb_spark
        cmpa #2
        lbeq p3_encounter_tick
        cmpa #5
        bne p3_reaction_clock
        ldb 8,x
        cmpb #2
        bne p3_reaction_clock
        ldb 4,x
        cmpb #23
        beq p3_reaction_clock
        cmpb #13
        beq p3_reaction_clock
        ; Count the fallen pose's hold after its compositor bands exist.
        tst COMP_STAGE
        lbne p3_door_next
p3_reaction_clock
        dec 6,x
        lbne p3_door_next
        cmpa #4
        lbeq p3_warning_tick
        cmpa #1
        lbeq p3_open_tick
        cmpa #3
        lbeq p3_close_tick
        ; Customer reactions retain the doorway before the life-loss screen.
        tst 8,x
        bne p3_defeated_dispatch
        lda 4,x
        cmpa #42
        lbeq p3_customer_react_tick
        cmpa #90
        blo p3_defeated_dispatch
        cmpa #100
        lbls p3_customer_react_tick
p3_defeated_dispatch
        ; Only real defeated robbers tumble; other impact reactions close.
        lda 8,x
        cmpa #2
        bne p3_reaction_close
        ldb 10,x
        ldy #p3_defeated
        lda b,y
        cmpa 4,x
        bne p3_reaction_close
        ldy #p3_dropped
        lda b,y
        sta 4,x
        lda #18
        sta 6,x
        lbra p3_door_next
p3_reaction_close
        lda 23,x
        cmpa #$5A
        bne p3_reaction_close_pose
        lda 4,x
        cmpa #23
        bne p3_reaction_close_pose
        clr 23,x
        lbsr game_lose_life
        lbra p3_door_next
p3_reaction_close_pose
        lda 4,x
        cmpa #44
        lbeq p3_closed
        lda 8,x
        cmpa #1
        bne p3_reaction_done
        lda 4,x
        cmpa #PHASE3_HAT_JACK0
        beq p3_kid_jack
        cmpa #PHASE3_HAT_JACK1
        beq p3_kid_jack
        cmpa #PHASE3_HAT_BOX
        beq p3_kid_box
        cmpa #PHASE3_HAT_STAR
        beq p3_kid_star
        cmpa #PHASE3_HAT_MONEY
        bne p3_reaction_done
        lda #PHASE3_HAT_CLEARED
        sta 4,x
        lda #18
        sta 6,x
        lbra p3_door_next
p3_kid_box
        lda 9,x
        cmpa #1
        beq p3_kid_jack_start
        lda #PHASE3_HAT_STAR
        bra p3_kid_auto
p3_kid_star
        ldd #1000
        lbsr game_add_score
        lbsr p3_deposit_unit
        lda #PHASE3_HAT_MONEY
        bra p3_kid_auto
p3_kid_jack_start
        lda #8
        sta 23,x
        lda #PHASE3_HAT_JACK0
        bra p3_kid_auto
p3_kid_jack
        dec 23,x
        lbeq p3_start_close
        lda 4,x
        eora #1
        bra p3_kid_auto
p3_kid_auto
        sta 4,x
        lda #14
        sta 6,x
        lbra p3_door_next
p3_reaction_done
        lda 8,x
        cmpa #2
        lbne p3_start_close
        ldb 10,x
        ldy #p3_dropped
        lda b,y
        cmpa 4,x
        beq p3_reaction_empty
        lda 4,x
        cmpa #13
        lbne p3_start_close
        ; Empty is admitted only by a completed fair defeated/drop sequence.
        lda 23,x
        cmpa #$A5
        lbne p3_start_close
        clr 23,x
        lda 9,x
        cmpa #7
        lbeq p3_hostage
        lda 11,x
        bita #4
        lbne p3_followup
        lbra p3_start_close
p3_reaction_empty
        lda 9,x
        cmpa #7
        beq p3_reaction_gap
        lda 11,x
        bita #4
        lbeq p3_start_close
p3_reaction_gap
        lda #13
        sta 4,x
        lda #$A5
        sta 23,x
        lda #14
        sta 6,x
        lbra p3_door_next
p3_bomb_spark
        inc BOMB_ANIM_TICK
        lda BOMB_ANIM_TICK
        anda #7
        lbne p3_door_next
        inc BOMB_ANIM_STEP
        lda BOMB_ANIM_STEP
        cmpa #22
        blo p3_bomb_step_ready
        lda #20
        sta BOMB_ANIM_STEP
p3_bomb_step_ready
        inc P3_GAME_HEAVY
        ldy #p3_burning_sequence
        lda a,y
        sta 23,x
        lbra p3_door_next
p3_script_tick
        dec 3,x
        lbne p3_door_next
p3_script_reload_start
        lda GAME_DIFFICULTY
        deca
        cmpa #7
        bls p3_script_diff
        lda #7
p3_script_diff
        ldy #PHASE3_SCRIPT_DIVIDERS
        lda a,y
        tst EASY_MODE_OPT
        beq p3_script_reload
        lda #120
        ldb GAME_DIFFICULTY
        cmpb #7
        blo p3_script_reload
        lda #112
p3_script_reload
        inc P3_GAME_HEAVY
        sta 3,x
        dec 2,x
        lbne p3_door_next
        tst EASY_MODE_OPT
        beq p3_warning_enter
        ; Count every non-idle door, including offscreen encounters/bombs.
        ldy #DOOR_STATE
        clrb
p3_busy_count
        tst 1,y
        beq p3_busy_next
        incb
        cmpb #4
        bhs p3_arrival_defer
p3_busy_next
        leay DOOR_STATE_BYTES,y
        cmpy #DOOR_STATE+12*DOOR_STATE_BYTES
        blo p3_busy_count
        bra p3_warning_enter
p3_arrival_defer
        lda #1
        sta 2,x
        lbra p3_door_next
p3_warning_enter
        lda #4
        sta 1,x
        clr 5,x
        lda #8
        sta 16,x
        lda #60
        tst EASY_MODE_OPT
        beq p3_warning_initial
        lda #80
p3_warning_initial
        sta 6,x
        lbra p3_door_next
p3_warning_tick
        inc P3_GAME_HEAVY
        inc 5,x
        ldb 5,x
        cmpb #5
        bhs p3_arrival
        ldy #PHASE3_APPROACH_DELAYS
        lda b,y
        tst VISITOR_TEST_MODE
        beq p3_warning_not_vtest
        lda #10
        bra p3_warning_hold
p3_warning_not_vtest
        tst EASY_MODE_OPT
        beq p3_warning_hold
        lda #80
        cmpb #4
        blo p3_warning_hold
        lda #200
p3_warning_hold
        sta 6,x
        ldy #p3_warning_poses
        lda b,y
        sta 16,x
        lbra p3_door_next
p3_arrival
        inc P3_GAME_HEAVY
        ; Stage six hazards only apply outside the three visible doors.
        lda DOOR_INDEX
        suba ACTIVE_DOOR_BASE
        bpl p3_visible_mod
        adda #12
p3_visible_mod
        cmpa #3
        lbhs p3_offscreen_arrival
        ; Visible door interlock: hold closed while room moves or cooldown runs.
        tst SCROLL_REMAINING
        bne p3_arrival_hold
        tst P3_SCROLL_LOCKED
        bne p3_arrival_cd
        lda INPUT_HELD
        anda #3
        cmpa #1
        beq p3_arrival_hold
        cmpa #2
        beq p3_arrival_hold
        lda INPUT_MOVE_PENDING
        cmpa #1
        beq p3_arrival_hold
        cmpa #2
        beq p3_arrival_hold
p3_arrival_cd
        tst VISITOR_TEST_MODE
        lbne p3_normal_arrival
        tst DOOR_OPEN_COOLDOWN
        lbne p3_arrival_hold
        lbra p3_normal_arrival
p3_arrival_hold
        lda #4
        sta 1,x
        sta 5,x
        lda #22
        sta 16,x
        lda #1
        sta 6,x
        lbra p3_door_next
p3_offscreen_arrival
        tst 10,x
        beq p3_bomb_spawn
        lda 19,x
        bita #1
        lbne p3_closed
        tst 7,x
        beq p3_bomb_spawn
        ldy #PHASE3_THEFT_THRESHOLD_0
        lda GAME_DIFFICULTY
        cmpa #7
        blo p3_theft_table
        ldy #PHASE3_THEFT_THRESHOLD_1
p3_theft_table
        ldb THEFT_THRESHOLD_INDEX
        lda TOTAL_DEPOSITS
        cmpa b,y
        blo p3_bomb_spawn
        clr 7,x
        dec DEPOSITED_DOORS
        lda 19,x
        ora #2
        sta 19,x
        ldu #THEFT_FLASH_TIMER
        lda #48
        sta THEFT_FLASH_ACTIVE
        ldb DOOR_INDEX
        sta b,u
        ldb THEFT_THRESHOLD_INDEX
        lda b,y
        cmpa #200
        beq p3_theft_no_advance
        inc THEFT_THRESHOLD_INDEX
p3_theft_no_advance
        lbra p3_closed
p3_bomb_spawn
        lda 19,x
        bita #1
        lbne p3_closed
        tst 7,x
        lbne p3_closed
        tst BOMB_DOOR
        lbne p3_closed
        lda GAME_DIFFICULTY
        deca
        lsla
        ldy #PHASE3_BOMB_THRESHOLD_TABLES
        ldy a,y
        ldb BOMB_THRESHOLD_INDEX
        lda ROBBER_OUTCOMES
        cmpa b,y
        lblo p3_closed
        lda b,y
        cmpa #200
        beq p3_bomb_guard
        inc BOMB_THRESHOLD_INDEX
p3_bomb_guard
        lda DOOR_INDEX
        inca
        sta BOMB_DOOR
        ldd #990
        std BOMB_FUSE
        clr BOMB_ANIM_TICK
        clr BOMB_ANIM_STEP
        clr 23,x
        lda #255
        sta BOMB_CACHE_STEP
        lda #PHASE3_BOMB_ACTIVE_ID
        sta 4,x
        lda #13
        sta 15,x
        lda #6
        sta 1,x
        clr 5,x
        lda #255
        sta 6,x
        lda #13
        lbsr game_sfx
        lbra p3_door_next
p3_normal_arrival
        clr 23,x
        clr 4,x
        clr 15,x
        lda 19,x
        bita #2
        beq p3_arrival_not_thief
        anda #$FD
        sta 19,x
        lda #2
        sta 8,x
        lda #1
        sta 10,x
        clr 9,x
        lda #$20
        sta 11,x
        bra p3_arrival_pose_ready
p3_arrival_not_thief
        tst VISITOR_TEST_MODE
        bne p3_normal_arrival_vtest
        lbsr p3_peek_gate
        lbsr p3_consume_poster
p3_arrival_pose_ready
        lbsr p3_arrival_pose
        lda GAME_DIFFICULTY
        bne p3_cd_nonzero
        inca
p3_cd_nonzero
        deca
        cmpa #15
        bls p3_cd_idx_ok
        lda #15
p3_cd_idx_ok
        ldy #p3_door_open_cooldown_table
        lda a,y
        sta DOOR_OPEN_COOLDOWN
        bra p3_normal_arrival_open
p3_normal_arrival_vtest
        lbsr p3_arrival_pose
p3_normal_arrival_open
        ifdef PHASE5
        lda #8
        lbsr game_sfx
        endc
        lda #1
        sta TELLER_EVENT
        ldd 20,x
        addd #12
        std TELLER_OPEN_WORLD
        lda #1
        sta P3_SCROLL_LOCKED
        clr INPUT_MOVE_PENDING
        lda #1
        sta 1,x
        sta 15,x
        lbsr p3_queue_shutter
        clr 5,x
        lda #4
        sta 6,x
        lbra p3_door_next
; Visible stationary frames must finish before advancing. Offscreen and moving
; encounters keep their timer cadence; the sliver cache is repaired on stop.
; Both shutter helpers require X = DOOR_STATE + DOOR_INDEX*DOOR_STATE_BYTES.
; The door dispatcher and the separate FIRING_DOOR path establish this pair.
p3_shutter_presented
        lda 15,x
        cmpa #6
        beq p3_shutter_ready
        cmpa #12
        beq p3_shutter_ready
        tst SCROLL_REMAINING
        bne p3_shutter_ready
        ldd 20,x
        subd DRAW_SCROLL
        cmpd #$FFE8
        bge p3_shutter_normal
        addd #432
p3_shutter_normal
        cmpd #112
        bge p3_shutter_ready
        lda DOOR_INDEX
        ldb #4
        mul
        ldy #OWNER_DOOR_A
        leay d,y
        lda 15,x
        cmpa 1,y
        beq p3_shutter_ready
        lda #1
        sta 6,x
        orcc #1
        rts
p3_shutter_ready
        andcc #$FE
        rts
; Continue a finished band directly with the next shutter frame. This avoids
; charging HUD/cache admission VBLANKs between four-band animation frames.
; A busy band or repaint retains its snapshot and is never preempted here.
p3_queue_shutter
        tst SCROLL_REMAINING
        bne p3_queue_done
        ldd 20,x
        subd DRAW_SCROLL
        cmpd #$FFE8
        bge p3_queue_normal
        addd #432
p3_queue_normal
        cmpd #112
        bge p3_queue_done
        tst COMP_BAND
        bne p3_queue_done
        tst COMP_PASS
        bne p3_queue_done
        lda COMP_STAGE
        cmpa #1
        beq p3_queue_done
        lda DOOR_INDEX
        sta COMP_DOOR_IDX
        ldb #24
        mul
        ldy #DOOR_RENDER_STATE
        leay d,y
        lda 1,x
        sta 1,y
        lda 4,x
        sta 4,y
        lda 7,x
        sta 7,y
        lda 15,x
        sta 15,y
        ldd 22,x
        std 22,y
        lda #2
        sta COMP_STAGE
p3_queue_done
        rts
p3_open_tick
        lbsr p3_shutter_presented
        lbcs p3_door_next
        inc 5,x
        ldb 5,x
        cmpb #6
        bhs p3_opened
        ldy #PHASE3_OPEN_IDS
        lda b,y
        sta 15,x
        lbsr p3_queue_shutter
        lda #4
        sta 6,x
        lbra p3_door_next
p3_opened
        lda #2
        sta 1,x
        lda #13
        sta 15,x
        clr 5,x
        clr 13,x
        clr 14,x
        lda #60
        sta 6,x
        lda 8,x
        beq p3_customer_pose
        cmpa #1
        beq p3_kid_pose
        lda 11,x
        bita #2
        beq p3_robber_variant
        lda #1
        sta 10,x
p3_robber_variant
        tst VISITOR_TEST_MODE
        beq p3_robber_variant_ready
        lda VISITOR_TEST_INDEX
        ldb #5
        mul
        ldy #p3_vtest_table
        leay d,y
        lda 1,y
        sta 10,x
p3_robber_variant_ready
        lbsr p3_normalize_variant
        ldb 10,x
        lbsr p3_robber_pose
        lbsr p3_robber_reload
        lbra p3_door_next
p3_customer_pose
        clr 12,x
        clr 23,x
        lbsr p3_arrival_pose
        lda #20
        sta 6,x
        lbra p3_door_next
p3_kid_pose
        lbsr p3_hat_count
        tst 9,x
        bne p3_kid_shootable
        clr 12,x
        lda #16
        sta 6,x
        lbra p3_door_next
p3_kid_shootable
        lda #36
        sta 4,x
        lda #150
        tst EASY_MODE_OPT
        beq p3_kid_initial_timer
        lda #220
p3_kid_initial_timer
        sta 6,x
        lbra p3_door_next
p3_encounter_tick
        lda 8,x
        cmpa #2
        lbeq p3_robber_tick
        dec 6,x
        beq p3_visitor_step
        lbra p3_door_next
p3_visitor_step
        cmpa #1
        lbeq p3_start_close
        lda 5,x
        cmpa #5
        lbeq p3_customer_departed
        cmpa #6
        lbeq p3_customer_ambush
        lda 9,x
        cmpa #3
        bne p3_customer_advance
        lda 5,x
        ldb 10,x
        andb #1
        cmpb #1
        bne p3_multi_male_stage
        cmpa #3
        bra p3_multi_stage_check
p3_multi_male_stage
        cmpa #2
p3_multi_stage_check
        bne p3_customer_advance
        lda 12,x
        cmpa #2
        bhs p3_customer_advance
        inc 12,x
        dec 5,x
        lda #18
        sta 6,x
        lbra p3_customer_next_pose
p3_customer_advance
        inc 5,x
        lda 5,x
        cmpa #5
        blo p3_customer_stage_valid
        ldb 10,x
        cmpb #3
        lbne p3_customer_finished
p3_customer_stage_valid
        ldb 10,x
        andb #1
        cmpb #1
        bne p3_customer_male_deposit
        cmpa #3
        bra p3_customer_deposit_stage
p3_customer_male_deposit
        cmpa #2
p3_customer_deposit_stage
        bne p3_customer_next_pose
        lbsr game_deposit
p3_customer_next_pose
        lda 10,x
        ldb #5
        mul
        addb 5,x
        ldy #p3_customer_durations
        lda b,y
        sta 6,x
        lda 10,x
        ldb #5
        mul
        addb 5,x
        ldy #p3_customer_poses
        lda b,y
        sta 4,x
        lbra p3_door_next

; Also used before shutter opening: the visitor is already behind it.
p3_arrival_pose
        ldb 10,x
        lda 8,x
        beq p3_arrival_customer
        cmpa #1
        beq p3_arrival_kid
        lda 11,x
        bita #2
        beq p3_arrival_robber
        ldb #1
        stb 10,x
p3_arrival_robber
        lbsr p3_normalize_variant
        lda 5,x
        pshs a
        clr 5,x
        lbsr p3_robber_pose
        puls a
        sta 5,x
        rts
p3_arrival_customer
        ldy #p3_customer_arrivals
        lda b,y
        sta 4,x
        rts
p3_arrival_kid
        lbsr p3_hat_count
        lda #36
        sta 4,x
        lda #150
        tst EASY_MODE_OPT
        beq p3_kid_arrival_timer
        lda #220
p3_kid_arrival_timer
        sta 6,x
        rts
p3_normalize_variant
        lda 10,x
        cmpa #2
        beq p3_normalize_done
        lda 9,x
        cmpa #2
        beq p3_normalize_blue
        cmpa #1
        beq p3_normalize_red
        cmpa #3
        bne p3_normalize_done
p3_normalize_red
        lda #1
        sta 10,x
        rts
p3_normalize_blue
        clr 10,x
p3_normalize_done
        ldb 10,x
        rts
; Disguise clears at stage two; peeking stages retain authentic opaque poses.
p3_robber_pose
        ldb 10,x
        ldy #p3_robber_standing
        lda 11,x
        bita #1
        beq p3_pose_table
        ldy #p3_customer_arrivals
p3_pose_table
        lda b,y
        ldb 11,x
        bitb #$20
        beq p3_pose_not_thief
        lda #80
        tst 5,x
        bne p3_pose_not_thief
        lda #83
p3_pose_not_thief
        sta 4,x
p3_robber_visibility
        lda 9,x
        beq p3_visibility_done
        cmpa #3
        bhi p3_robber_peek_visibility
        ; Hostage tables retain shared blue/red attributes through reveal.
        deca
        ldb #6
        mul
        addb 5,x
        lda 10,x
        cmpa #2
        bne p3_hostage_blue
        addb #3
p3_hostage_blue
        ldy #p3_hostage_poses
        lda b,y
        sta 4,x
        rts
p3_robber_peek_visibility
        cmpa #5
        blo p3_visibility_done
        cmpa #7
        bhi p3_visibility_done
        ; Native $5DEA maps unexpected red to the green peeking family.
        ldb 10,x
        beq p3_peek_blue
        ldb #2
        stb 10,x
p3_peek_blue
        suba #5
        lsla
        ldy #p3_peek_pose_tables
        ldy a,y
        ldb 5,x
        lda b,y
        tst 10,x
        beq p3_peek_pose_store
        ; Each stage row has an adjacent green row, stride eight.
        leay 8,y
        lda b,y
p3_peek_pose_store
        sta 4,x
p3_visibility_done
        rts

p3_robber_tick
        tst 17,x
        beq p3_robber_stage
        tst 6,x
        beq p3_robber_clock
        tst COMP_STAGE
        lbne p3_door_next
p3_robber_clock
        lda 14,x
        ldb #16
        tst EASY_MODE_OPT
        beq p3_reaction_rate
        ldb #8
p3_reaction_rate
        pshs b
        adda ,s+
p3_fraction
        cmpa #10
        blo p3_fraction_done
        suba #10
        inc 13,x
        bra p3_fraction
p3_fraction_done
        sta 14,x
p3_robber_stage
        tst 6,x
        beq p3_robber_step
        dec 6,x
        lbra p3_door_next
p3_robber_step
        lda 9,x
        cmpa #4
        bne p3_robber_normal_step
        lda 12,x
        cmpa #1
        beq p3_two_gun_step
p3_robber_normal_step
        inc 5,x
        lda 5,x
        cmpa #2
        bne p3_robber_reveal_done
        lda 11,x
        anda #$FE
        sta 11,x
p3_robber_reveal_done
        ldb 9,x
        ldy #PHASE3_ROBBER_TERMINAL_STAGE
        lda b,y
        cmpa 5,x
        beq p3_robber_fires
        ldy #PHASE3_ROBBER_DRAW_STAGE
        lda b,y
        cmpa 5,x
        blo p3_robber_after_draw
        beq p3_robber_draw
        ldb 10,x
        lbsr p3_robber_pose
        bra p3_robber_load_next
p3_robber_after_draw
        ldb 10,x
        ldy #p3_robber_drawing
        lda b,y
        ldb 11,x
        bitb #$20
        beq p3_draw_not_thief
        lda #82
p3_draw_not_thief
        sta 4,x
        bra p3_robber_load_next
p3_robber_draw
        lda #1
        sta 17,x
        clr 13,x
        clr 14,x
        ldb 10,x
        ldy #p3_robber_reaching
        lda b,y
        ldb 11,x
        bitb #$20
        beq p3_reach_not_thief
        lda #81
p3_reach_not_thief
        sta 4,x
p3_robber_load_next
        ; Hostage tables cover stages 0..2 only; reach/draw is shared.
        lda 5,x
        cmpa #3
        blo p3_robber_load_visibility
        lda 9,x
        cmpa #3
        bls p3_robber_load_timer
p3_robber_load_visibility
        lbsr p3_robber_visibility
p3_robber_load_timer
        lbsr p3_robber_reload
        lbra p3_door_next
p3_two_gun_step
        inc 5,x
        lda 5,x
        cmpa #3
        beq p3_robber_fires
        lda #41
        ldb 5,x
        cmpb #1
        beq p3_two_gun_pose
        lda #60
p3_two_gun_pose
        sta 4,x
        lda #24
        tst EASY_MODE_OPT
        beq p3_two_gun_timer
        lda #48
p3_two_gun_timer
        sta 6,x
        lbra p3_door_next
p3_robber_fires
        lda DOOR_INDEX
        suba ACTIVE_DOOR_BASE
        bpl p3_fire_visible_mod
        adda #12
p3_fire_visible_mod
        cmpa #3
        lbhs p3_start_close
        lda DOOR_INDEX
        inca
        sta FIRING_DOOR
        lda #7
        sta 1,x
        lda #24
        sta 6,x
        clr 5,x
        lda 9,x
        cmpa #4
        bne p3_fire_regular_pose
        lda 12,x
        cmpa #1
        bne p3_fire_regular_pose
        lda #60
        bra p3_fire_pose_ready
p3_fire_regular_pose
        ldb 10,x
        ldy #p3_robber_drawing
        lda b,y
        ldb 11,x
        bitb #$20
        beq p3_fire_pose_ready
        lda #82
p3_fire_pose_ready
        sta 4,x
        clr 23,x
        lda #6
        lbsr game_sfx
        lbra game_return
p3_robber_reload
        ldb 9,x
        ldy #PHASE3_ROBBER_TERMINAL_STAGE
        lda b,y
        ldb GAME_DIFFICULTY
        decb
        mul
        addb 5,x
        adca #0
        pshs d
        ldb 9,x
        lslb
        ldy #PHASE3_ROBBER_DELAY_TABLES
        ldy b,y
        puls d
        lda d,y
        tst EASY_MODE_OPT
        beq p3_robber_normal_delay
        pshs a
        ldb 9,x
        ldy #PHASE3_ROBBER_DRAW_STAGE
        lda 5,x
        cmpa b,y
        puls a
        blo p3_robber_double
        ldb #3
        bra p3_robber_scale
p3_robber_double
        ldb #2
p3_robber_scale
        mul
        tsta
        bne p3_robber_clamp
        cmpb #240
        bls p3_robber_scaled
p3_robber_clamp
        ldb #240
p3_robber_scaled
        tfr b,a
p3_robber_delay_store
        sta 6,x
        rts
p3_robber_normal_delay
        pshs a
        ldb 9,x
        ldy #PHASE3_ROBBER_DRAW_STAGE
        lda 5,x
        cmpa b,y
        puls a
        blo p3_robber_delay_store
        adda #8
        bra p3_robber_delay_store

p3_close_tick
        lbsr p3_shutter_presented
        lbcs p3_door_next
        inc 5,x
        ldb 5,x
        cmpb #6
        bhs p3_closed
        ldy #PHASE3_CLOSE_IDS
        lda b,y
        sta 15,x
        lbsr p3_queue_shutter
        lda #4
        sta 6,x
        lbra p3_door_next
p3_closed
        clr 23,x
        inc 18,x
        lbsr p3_schedule
        clr 1,x
        clr 4,x
        clr 15,x
        clr 16,x
        clr 17,x
        lda #2
        tst EASY_MODE_OPT
        beq p3_closed_delay
        lda #3
p3_closed_delay
        sta 2,x
p3_door_next
        ldx DOOR_PTR
        leax DOOR_STATE_BYTES,x
        ldb DOOR_INDEX
        incb
        cmpb #12
        lblo p3_door_tick
p3_tick_done_checks
        stb DOOR_INDEX
        lbsr p3_compute_scroll_lock
        tst GAME_STATE
        lbne game_return
        tst VISITOR_TEST_MODE
        lbne p3_vtest_tick
        lda EXTRA_COUNT
        cmpa #5
        bhs p3_extra_complete
        lda DEPOSITED_DOORS
        cmpa #12
        bhs p3_round_complete
game_return
        rts
p3_extra_complete
        lda #3
        lbsr game_screen
        lda #2
        lbra game_music
p3_round_complete
        lda #96
        sta ROUND_CLEAR_PENDING
        lda ACTIVE_DOOR_BASE
        ldb #24
        mul
        ldx #DOOR_STATE
        leax d,x
        lda #31
        sta 4,x
        lda #13
        sta 15,x
        lda #5
        sta 1,x
        lda #255
        sta 6,x
        lda #2
        lbra game_music
p3_start_close
        lda #3
        sta 1,x
        clr 5,x
        lda #7
        sta 15,x
        lbsr p3_queue_shutter
        lda #4
        sta 6,x
        lbra p3_door_next

game_actions
        lda INPUT_ACTION_PENDING
        anda #$1C
        lbeq p3_actions_done
        lda #4
        sta INPUT_BIT
        clr SLOT_INDEX
p3_action
        lda INPUT_ACTION_PENDING
        bita INPUT_BIT
        beq p3_action_next
        ldd SHOT_COUNT
        addd #1
        std SHOT_COUNT
        lda #5
        lbsr game_sfx
        ; Target the displayed owner, independent of the in-flight draw owner.
        ldd FRONT_SCROLL
        addd #26
        cmpd #432
        blo p3_target_mod
        subd #432
p3_target_mod
        clr DOOR_INDEX
p3_target_divide
        cmpd #36
        blo p3_target_ready
        subd #36
        inc DOOR_INDEX
        bra p3_target_divide
p3_target_ready
        lda DOOR_INDEX
        adda SLOT_INDEX
        cmpa #12
        blo p3_action_index
        suba #12
p3_action_index
        sta DOOR_INDEX
        ldb #24
        mul
        ldx #DOOR_STATE
        leax d,x
        stx DOOR_PTR
        lbsr game_shot
p3_action_next
        tst GAME_STATE
        bne p3_actions_done
        lsl INPUT_BIT
        inc SLOT_INDEX
        lda SLOT_INDEX
        cmpa #3
        blo p3_action
p3_actions_done
        clr INPUT_ACTION_PENDING
        rts

game_shot
        lda DOOR_INDEX
        inca
        cmpa BOMB_DOOR
        beq p3_defuse
p3_shot_regular
        lda 1,x
        cmpa #2
        beq p3_visitor_shot
        tsta
        beq p3_shot_closed
        cmpa #4
        bne p3_shot_ignore
p3_shot_closed
        lda #45
        sta 4,x
        lda #13
        sta 15,x
        lda #9
        sta 23,x
        sta DOOR_IMPACT_ACTIVE
p3_shot_ignore
        ; Ineligible shots retain the encounter and shutter unchanged.
        rts

p3_defuse
        clr BOMB_DOOR
        ldd #0
        std BOMB_FUSE
        ldd #100
        lbsr game_add_score
        lda #44
        sta 4,x
        lda #5
        sta 1,x
        lda #10
        sta 6,x
        rts
p3_visitor_shot
        lda 8,x
        beq p3_customer_shot
        cmpa #1
        beq p3_kid_shot
        lbra p3_robber_shot
p3_hat_count
        lda #3
        ldb GAME_DIFFICULTY
        cmpb #3
        blo p3_hat_store
        inca
        cmpb #5
        blo p3_hat_store
        inca
p3_hat_store
        sta 12,x
        sta 23,x
        rts
p3_customer_shot
        lda #2
        sta FAILURE_REASON
        lda #7
        lbsr game_sfx
        clr 5,x
        lda #4
        sta 12,x
        lbsr p3_customer_react_pose
        lda #5
        sta 1,x
        lda #24
        sta 6,x
        rts
p3_customer_react_tick
        dec 12,x
        beq p3_customer_react_end
        inc 5,x
        lda 5,x
        cmpa #3
        blo p3_customer_react_next
        lda #1
        sta 5,x
p3_customer_react_next
        lbsr p3_customer_react_pose
        lda #18
        sta 6,x
        lbra p3_door_next
p3_customer_react_end
        tst VISITOR_TEST_MODE
        lbne p3_start_close
        lbsr game_lose_life
        lbra p3_door_next
p3_customer_react_pose
        ldb 10,x
        lda #3
        mul
        addb 5,x
        ldy #p3_customer_shot_poses
        lda b,y
        sta 4,x
        rts
p3_kid_shot
        tst 12,x
        beq p3_kid_return
        lda #90
        tst EASY_MODE_OPT
        beq p3_kid_refresh_timer
        lda #120
p3_kid_refresh_timer
        sta 6,x
        dec 12,x
        lda 23,x
p3_kid_points_base
        suba 12,x
        ldb #100
        mul
        lbsr game_add_score
        lda #36
        ldb 12,x
        cmpb #3
        bhs p3_kid_pose_store
        lda #39
        suba 12,x
p3_kid_pose_store
        sta 4,x
        lda #17
        lbsr game_sfx
        tst 12,x
        bne p3_kid_return
        lda #5
        sta 1,x
        lda #14
        sta 6,x
p3_kid_return
        rts
p3_robber_shot
        ; Stage-dependent hit eligibility decoded at $566A-$56A1.
        lda 9,x
        cmpa #5
        blo p3_vulnerable
        cmpa #7
        bhi p3_vulnerable
        suba #5
        lsla
        ldy #p3_vulnerability_tables
        ldy a,y
        ldb 5,x
        lda b,y
        lbeq p3_fair_return
p3_vulnerable
        tst 17,x
        lbne p3_fair
        lda 11,x
        bita #1
        beq p3_untimed
        lda #1
        sta FAILURE_REASON
        lda #23
        sta 4,x
        lda #7
        lbsr game_sfx
        tst EASY_MODE_OPT
        lbne p3_reaction
        tst VISITOR_TEST_MODE
        lbne p3_reaction
        lda 11,x
        bita #$40
        lbne p3_reaction
        lda #$5A
        sta 23,x
        lbra p3_reaction
p3_untimed
        lda 11,x
        bita #$10
        bne p3_untimed_two
        lda 9,x
        cmpa #4
        bne p3_untimed_award
p3_untimed_two
        lda 12,x
        cmpa #1
        bls p3_untimed_award
        dec 12,x
        bra p3_two_hit_stagger
p3_untimed_award
        lda 11,x
        ora #$80
        sta 11,x
        ldd #PHASE3_ROBBER_UNTIMED_POINTS
        lbsr game_add_score
        inc ROBBER_OUTCOMES
        lbra p3_fair_pose
p3_fair
        lda 11,x
        bita #$10
        bne p3_two_hit
        lda 9,x
        cmpa #4
        bne p3_fair_score
p3_two_hit
        dec 12,x
        bne p3_two_hit_stagger
        ldd #PHASE3_ROBBER_TWO_HIT_POINTS
        bra p3_fair_award
p3_fair_return
        rts
p3_two_hit_stagger
        lda #17
        lbsr game_sfx
        lda #1
        sta 17,x
        clr 5,x
        lda #30
        sta 4,x
        lda #24
        tst EASY_MODE_OPT
        beq p3_two_hit_timer
        lda #48
p3_two_hit_timer
        sta 6,x
        rts
p3_fair_score
        lda 13,x
        sta REACTION_DISPLAY
        bne p3_timed_score
        ldb 10,x
        lslb
        ldy #PHASE3_ROBBER_ZERO_POINTS
        ldd b,y
        bra p3_fair_award
p3_timed_score
        clrb
        ldy #PHASE3_ROBBER_REACTION_BANDS
p3_reaction_band
        pshs b
        lslb
        incb
        cmpa b,y
        puls b
        bls p3_band_found
        incb
        cmpb #6
        blo p3_reaction_band
p3_band_found
        lslb
        ldy #PHASE3_ROBBER_REACTION_POINTS
        ldd b,y
p3_fair_award
        pshs d
        lda 11,x
        anda #$7F
        sta 11,x
        puls d
        lbsr game_add_score
        ldd REACTION_SUM
        addb 13,x
        adca #0
        std REACTION_SUM
        inc REACTION_COUNT
        pshs x
        ldd REACTION_SUM
        ldx #0
p3_average_divide
        tsta
        bne p3_average_subtract
        cmpb REACTION_COUNT
        blo p3_average_round
p3_average_subtract
        subb REACTION_COUNT
        sbca #0
        leax 1,x
        bra p3_average_divide
p3_average_round
        lslb
        cmpb REACTION_COUNT
        blo p3_average_store
        leax 1,x
p3_average_store
        tfr x,d
        stb REACTION_DISPLAY
        puls x
        inc ROBBER_OUTCOMES
        tst 13,x
        bne p3_fair_pose
        lda 10,x
        cmpa #1
        bne p3_fair_pose
        lda EXTRA_COUNT
        cmpa #5
        bhs p3_fair_pose
        inc EXTRA_COUNT
p3_fair_pose
        lda 11,x
        bita #$20
        beq p3_no_recovery
        anda #$DF
        sta 11,x
        lbsr p3_deposit_unit
        ldd #1000
        lbsr game_add_score
p3_no_recovery
        lda #16
        lbsr game_sfx
        ldb 10,x
        ldy #p3_defeated
        lda b,y
        sta 4,x
        lbra p3_defeated_reaction
p3_hostage
        lda #2
        sta 1,x
        lda 11,x
        anda #8
        beq p3_remap_clear
        ldy #PHASE3_TABLE_BIT3_SET_58D8
        bra p3_remap
p3_remap_clear
        ldy #PHASE3_TABLE_BIT3_CLEAR_58D5
p3_remap
        ldb 10,x
        lda b,y
        ldb 11,x
        bitb #8
        beq p3_remap_male
        tsta
        bne p3_remap_ready
        lda #3
        bra p3_remap_ready
p3_remap_male
        ; $3A22/$3A24 point at the identical blue male attribute sequence.
        ; Logical slot 1 is female, so native male 1 aliases blue slot 0.
        cmpa #1
        bne p3_remap_ready
        clra
p3_remap_ready
        sta 10,x
        adda #24
        sta 4,x
        clr 8,x
        clr 5,x
        lda #20
        sta 6,x
        lbsr p3_arrival_pose
        lbra p3_door_next
p3_followup
        lda #2
        sta 1,x
        lda 11,x
        bita #4
        beq p3_defeated_reaction
        ldb 10,x
        ldy #PHASE3_ROBBER_FOLLOWUP
        lda b,y
        sta 10,x
        lda 11,x
        anda #$FB
        sta 11,x
        clr 9,x
        ldb 10,x
        ldy #p3_robber_standing
        lda b,y
        sta 4,x
        clr 17,x
        clr 5,x
        lbsr p3_robber_reload
        lbra p3_door_next
p3_defeated_reaction
        lda #5
        sta 1,x
        lda #18
        sta 6,x
        rts
p3_reaction
        lda #5
        sta 1,x
        lda #24
        sta 6,x
        rts

game_deposit
        lda 7,x
        cmpa #3
        bls p3_deposit_tier
        lda #3
p3_deposit_tier
        lsla
        ldy #PHASE3_DEPOSIT_POINTS
        ldd a,y
        pshs d
        lda 9,x
        cmpa #3
        puls d
        bne p3_customer_award
        ldd #1000
p3_customer_award
        lbsr game_add_score
        lbsr p3_deposit_unit
        lda 9,x
        cmpa #1
        bne p3_deposit_sound
        lbsr p3_deposit_unit
p3_deposit_sound
        ifdef PHASE5
        lda #22
        sta AUDIO_EVENT
        endc
        lda #21
        lbra game_sfx
p3_deposit_unit
        tst 7,x
        bne p3_deposit_existing
        inc DEPOSITED_DOORS
p3_deposit_existing
        inc 7,x
        inc TOTAL_DEPOSITS
        lda #12
        sta 22,x
        rts

game_lose_life
        ifdef PHASE6
        tst P6_DEMO
        bne p3_loss_return
        endc
        tst VISITOR_TEST_MODE
        bne p3_loss_return
        tst GAME_STATE
        bne p3_loss_return
        lda #4
        lbsr game_screen
p3_loss_return
        rts

; Input D is an unsigned award <=65535. Preserve caller registers.
game_add_score
        inc P3_GAME_HEAVY
        pshs d,x,y,u
        std SCORE_ADDEND
        ldx #SCORE_DIGITS+2
        ldy #p3_decimal_weights+4
        ldb #5
        stb P3_COUNTER
p3_score_digit
        clr P3_TEMP
p3_score_divide
        ldd SCORE_ADDEND
        cmpd ,y
        blo p3_score_remainder
        subd ,y
        std SCORE_ADDEND
        inc P3_TEMP
        bra p3_score_divide
p3_score_remainder
        lda ,x
        adda P3_TEMP
        sta ,x+
        leay 2,y
        dec P3_COUNTER
        bne p3_score_digit
        ldx #SCORE_DIGITS+6
        ldb #6
p3_score_carry
        lda ,x
        cmpa #10
        blo p3_score_next
        suba #10
        sta ,x
        inc -1,x
p3_score_next
        leax -1,x
        decb
        bne p3_score_carry
        lda SCORE_DIGITS
        cmpa #10
        blo p3_score_hi
        ldx #SCORE_DIGITS
        ldb #7
        lda #9
p3_score_saturate
        sta ,x+
        decb
        bne p3_score_saturate
p3_score_hi
        ifdef PHASE6
        tst P6_DEMO
        lbne p3_score_done
        endc
        ldx #SCORE_DIGITS
        ldy #HI_DIGITS
        lbsr game_compare_score
        bls p3_life_threshold
        ldx #SCORE_DIGITS
        ldy #HI_DIGITS
        ldb #7
p3_hi_copy
        lda ,x+
        sta ,y+
        decb
        bne p3_hi_copy
p3_life_threshold
        ; The complete visitor sweep can cross 70,000 points. Test Mode
        ; keeps its fixed life count while retaining visible score awards.
        tst VISITOR_TEST_MODE
        bne p3_score_done
        lda LIFE_THRESHOLD_INDEX
        cmpa #6
        bhs p3_score_done
        ldb #7
        mul
        ldy #PHASE3_LIFE_THRESHOLDS_DEFAULT
        lda DIP_OPTIONS
        bita #$10
        beq p3_life_table
        ldy #PHASE3_LIFE_THRESHOLDS_ALTERNATE
p3_life_table
        leay b,y
        ldx #SCORE_DIGITS
        lbsr game_compare_score
        blo p3_score_done
        inc GAME_LIVES
        inc LIFE_THRESHOLD_INDEX
        lda #20
        lbsr game_sfx
        bra p3_life_threshold
p3_score_done
        puls d,x,y,u,pc
; Lexicographic seven unpacked decimal digits. CC from final compare.
game_compare_score
        ldb #7
p3_compare_digit
        lda ,x+
        cmpa ,y+
        bne p3_compare_done
        decb
        bne p3_compare_digit
p3_compare_done
        rts

game_round_bonus
        ldd #0
        std ROUND_BONUS
        clr P3_LOOP
p3_bonus_deposit
        lda P3_LOOP
        cmpa TOTAL_DEPOSITS
        bhs p3_bonus_reaction
        cmpa #60
        bhs p3_bonus_reaction
        clrb
p3_bonus_tier
        cmpa #12
        blo p3_bonus_tier_found
        suba #12
        incb
        bra p3_bonus_tier
p3_bonus_tier_found
        lslb
        ldy #PHASE3_ROUND_DEPOSIT_TIERS
        ldd b,y
        addd ROUND_BONUS
        std ROUND_BONUS
        inc P3_LOOP
        bra p3_bonus_deposit
p3_bonus_reaction
        tst REACTION_COUNT
        beq p3_bonus_time
        ldd REACTION_SUM
        clr P3_LOOP
p3_bonus_divide
        tsta
        bne p3_bonus_subtract
        cmpb REACTION_COUNT
        blo p3_bonus_quotient
p3_bonus_subtract
        subb REACTION_COUNT
        sbca #0
        inc P3_LOOP
        bra p3_bonus_divide
p3_bonus_quotient
        cmpb #5
        blo p3_bonus_rounded
        inc P3_LOOP
p3_bonus_rounded
        lda P3_LOOP
        cmpa #10
        bhs p3_bonus_time
        nega
        adda #10
        ldb #100
        mul
        ; Multiply by ten without hardware division.
        std P3_TEMP
        lslb
        rola
        lslb
        rola
        addd P3_TEMP
        lslb
        rola
        addd ROUND_BONUS
        std ROUND_BONUS
p3_bonus_time
        lda TIME_UNITS
        ldb #100
        mul
        addd ROUND_BONUS
        std ROUND_BONUS
        lbra game_add_score

game_high_scores
        ldu #HIGH_SCORE_TABLE
        clr P3_LOOP
p3_hs_find
        ldx #SCORE_DIGITS
        tfr u,y
        lbsr game_compare_score
        bhi p3_hs_insert
        leau 16,u
        inc P3_LOOP
        lda P3_LOOP
        cmpa #10
        blo p3_hs_find
        rts
p3_hs_insert
        ; Shift backwards from row 8 to row 9, stopping at the insertion row.
        ldx #HIGH_SCORE_TABLE+144
p3_hs_shift
        stu P3_DEST
        cmpx P3_DEST
        bls p3_hs_write
        ldb #16
p3_hs_shift_byte
        lda -16,x
        sta ,x+
        decb
        bne p3_hs_shift_byte
        leax -32,x
        bra p3_hs_shift
p3_hs_write
        ifdef PHASE6
        ; Includes a tenth-place insertion, where no rows move.
        stu P6_RANK
        ldd VBLANK_COUNT
        subd P6_TIME
        std P6_TIME
        endc
        ldx #SCORE_DIGITS
        ldb #7
p3_hs_score
        lda ,x+
        sta ,u+
        decb
        bne p3_hs_score
        lda GAME_ROUND
        sta ,u
        rts
; Deterministic visitor cycle gives every door all families and variants.
p3_schedule
        lda DOOR_INDEX
        adda 18,x
p3_schedule_family
        cmpa #3
        blo p3_schedule_family_done
        suba #3
        bra p3_schedule_family
p3_schedule_family_done
        sta 8,x
        lda DOOR_INDEX
        adda 18,x
        adda GAME_ROUND
        sta P3_TEMP
p3_schedule_variant
        cmpa #3
        blo p3_schedule_variant_done
        suba #3
        bra p3_schedule_variant
p3_schedule_variant_done
        sta 10,x
        lda P3_TEMP
        ldb 8,x
        cmpb #2
        beq p3_schedule_mod5
        cmpb #1
        bne p3_schedule_customer
        anda #3
        beq p3_schedule_behavior
        deca
        bne p3_schedule_behavior
        inca
        bra p3_schedule_behavior
p3_schedule_customer
        anda #7
        tst 8,x
        bne p3_schedule_behavior
        anda #3
        bra p3_schedule_behavior
p3_schedule_mod5
        cmpa #5
        blo p3_schedule_behavior
        suba #5
        bra p3_schedule_mod5
p3_schedule_behavior
        sta 9,x
        ldy #p3_behavior_flags
        lda a,y
        sta 11,x
        tst 8,x
        bne p3_schedule_customer_done
        lda 10,x
        cmpa #1
        bne p3_schedule_customer_done
        lda P3_FEMALE_NEXT
        eora #1
        sta P3_FEMALE_NEXT
        beq p3_schedule_customer_done
        lda #3
        sta 10,x
p3_schedule_customer_done
        lda #2
        sta 12,x
        rts
; $4FA1-$4FC0: consume at most one deposited-door threshold per arrival.
; Called only at normal arrival, never on state-two overrides or chained returns.
p3_peek_gate
        lda 8,x
        cmpa #2
        bne p3_peek_gate_done
        lda 9,x
        cmpa #5
        bhs p3_peek_gate_done
        lda GAME_DIFFICULTY
        deca
        lsla
        ldy #PHASE3_PEEK_GATING_TABLES
        ldy a,y
        ldb PEEK_THRESHOLD_INDEX
        lslb
        leay b,y
        lda ,y
        cmpa #200
        bhs p3_peek_gate_done
        cmpa DEPOSITED_DOORS
        bhi p3_peek_gate_done
        inc PEEK_THRESHOLD_INDEX
        lda 1,y
        sta 9,x
        ldy #p3_behavior_flags
        lda a,y
        sta 11,x
        lda DOOR_INDEX
        adda GAME_TICK+1
        anda #1
        lsla
        sta 10,x
p3_peek_gate_done
        rts
; Departure stages 5/6 reserve byte 23 for the advertised door / empty gap.
p3_customer_finished
        lda 9,x
        cmpa #3
        lbeq p3_start_close
        lda 10,x
        anda #1
        cmpa #1
        lbeq p3_customer_departed
        ldb POSTER_THRESHOLD_INDEX
        ldy #p3_poster_thresholds
        lda b,y
        cmpa #200
        lbeq p3_customer_departed
        cmpa TOTAL_DEPOSITS
        lbhi p3_customer_departed
        ldy #RED_POSTER_QUEUE
        ldb #8
p3_poster_free
        tst ,y
        beq p3_poster_target
        leay 1,y
        decb
        bne p3_poster_free
        lbra p3_customer_departed
p3_poster_target
        pshs x,y
        lda DOOR_INDEX
        ldb #12
p3_poster_find
        inca
        cmpa #12
        blo p3_poster_index
        clra
p3_poster_index
        cmpa DOOR_INDEX
        beq p3_poster_skip
        pshs d
        ldb #24
        mul
        ldx #DOOR_STATE
        leax d,x
        tst 7,x
        puls d
        beq p3_poster_found
p3_poster_skip
        decb
        bne p3_poster_find
        puls x,y
        lbra p3_customer_departed
p3_poster_found
        inca
        puls x,y
        sta ,y
        sta 23,x
        inc POSTER_THRESHOLD_INDEX
        lda #5
        sta 5,x
        lda #32
        sta 6,x
        lda #47
        tst 10,x
        beq p3_poster_pose
        lda #51
p3_poster_pose
        sta 4,x
        lbra p3_door_next
p3_customer_departed
        ifdef PHASE5
        lda #9
        lbsr game_sfx
        endc
        tst 9,x
        lbne p3_start_close
        lda GAME_DIFFICULTY
        cmpa #2
        lblo p3_start_close
        lda #6
        sta 5,x
        lda #13
        sta 4,x
        lda #12
        sta 6,x
        clr 23,x
        lbra p3_door_next
p3_customer_ambush
        ; Logical customer 3 is the native var0 blue-dress bank. Robber
        ; tables retain native variants 0..2, so restore its native index.
        lda 10,x
        cmpa #3
        bne p3_customer_ambush_variant
        clr 10,x
p3_customer_ambush_variant
        lda #2
        sta 8,x
        clr 9,x
        clr 11,x
        clr 5,x
        clr 17,x
        lbsr p3_consume_poster
        lbsr p3_robber_pose
        lbsr p3_robber_reload
        lbra p3_door_next
p3_consume_poster
        lda 8,x
        cmpa #2
        bne p3_poster_return
        lda DOOR_INDEX
        inca
        ldy #RED_POSTER_QUEUE
        ldb #8
p3_poster_scan
        cmpa ,y
        beq p3_poster_red
        leay 1,y
        decb
        bne p3_poster_scan
p3_poster_return
        rts
p3_poster_red
        clr ,y
        lda #1
        sta 10,x
        ; Disable peek remapping after the poster has selected red.
        clr 9,x
        clr 11,x
        rts
p3_poster_thresholds
        fcb 3,6,9,12,15,18,21,24,27,30,200


        include "phase3_animations.inc"
        include "phase3_tables.inc"
; Startup only: byte offsets bound the general merge; the remaining suffix
; contains only opaque pairs and can be copied directly into the RAM row.
p3_build_shutter_spans
        ldy #PHASE3_EXPANDED_TABLE
        ldx #P3_SHUTTER_SPANS
        clr P3_TEMP
p3_span_pose
        clr P3_COUNTER
        lda ,y+
        sta GIME_PAR+5
        ldu ,y++
        lda #112
        sta P3_ROW
p3_span_row
        lda #24
        sta ,x
        clr 1,x
        clr P3_WIDTH
p3_span_byte
        lda ,u+
        beq p3_span_transparent
        ldb ,x
        cmpb #24
        bne p3_span_mask
        ldb P3_WIDTH
        andb #$FE
        stb ,x
p3_span_mask
        bita #$F0
        beq p3_span_transparent
        bita #$0F
        bne p3_span_next
p3_span_transparent
        ldb P3_WIDTH
        andb #$FE
        addb #2
        stb 1,x
p3_span_next
        inc P3_WIDTH
        lda P3_WIDTH
        cmpa #24
        blo p3_span_byte
        lda 1,x
        cmpa P3_COUNTER
        bls p3_span_max
        sta P3_COUNTER
p3_span_max
        leax 2,x
        dec P3_ROW
        bne p3_span_row
        pshs y
        ldy #P3_SHUTTER_OPAQUE
        ldb P3_TEMP
        lda P3_COUNTER
        sta b,y
        puls y
        inc P3_TEMP
        lda P3_TEMP
        cmpa #14
        blo p3_span_pose
        rts
p3_door_open_cooldown_table
        fcb 48,24,16,8,8,16,1,1,1,8,1,1,1,8,1,1
p3_compute_scroll_lock
        lda ACTIVE_DOOR_BASE
        cmpa #12
        blo p3_slock_base_ok
        clra
p3_slock_base_ok
        ldb #3
        pshs b
p3_slock_loop
        pshs a
        ldb #24
        mul
        ldy #DOOR_STATE
        leay d,y
        lda 1,y
        beq p3_slock_ok
        cmpa #4
        beq p3_slock_ok
        cmpa #6
        beq p3_slock_ok
        puls a
        puls b
        lda #1
        sta P3_SCROLL_LOCKED
        clr INPUT_MOVE_PENDING
        rts
p3_slock_ok
        puls a
        inca
        cmpa #12
        blo p3_slock_next
        clra
p3_slock_next
        dec ,s
        bne p3_slock_loop
        puls b
        clr P3_SCROLL_LOCKED
        rts
p3_poll_test_key
        tst INPUT_OVERRIDE_EN
        bne p3_test_key_done
        lda #$EF
        sta $FF02
        lda $FF00
        bita #$04
        pshs cc
        lda #$FF
        sta $FF02
        puls cc
        bne p3_test_key_up
        tst INPUT_TEST_HELD
        bne p3_test_key_done
        inc INPUT_TEST_HELD
        tst VISITOR_TEST_MODE
        beq p3_test_key_enter
        lbsr p3_vtest_exit
        bra p3_test_key_changed
p3_test_key_enter
        lbsr p3_vtest_enter
p3_test_key_changed
        ; Defer the first restore even if an arrow is held during the toggle.
        clr P3_HUD_READY
        inc P3_GAME_HEAVY
        orcc #1
        rts
p3_test_key_up
        clr INPUT_TEST_HELD
p3_test_key_done
        andcc #$FE
        rts
p3_vtest_enter
        ldd #388
        std SCROLL_BYTE
        std DRAW_SCROLL
        std FRONT_SCROLL
        lda #1
        sta VISITOR_TEST_MODE
        sta GAME_ROUND
        sta GAME_DIFFICULTY
        lda #3
        sta GAME_LIVES
        clr VISITOR_TEST_INDEX
        clr VISITOR_TEST_PHASE
        clr VISITOR_TEST_WAIT
        ldd #0
        std LIFECYCLE_TILE
        lbsr game_reset_round
        lbra p3_begin_play
p3_vtest_exit
        clr VISITOR_TEST_MODE
        clr VISITOR_TEST_INDEX
        clr VISITOR_TEST_PHASE
        clr VISITOR_TEST_WAIT
        lda #1
        sta GAME_ROUND
        sta GAME_DIFFICULTY
        lbsr game_reset_round
        lda #1
        lbra game_screen
p3_vtest_tick
        lda VISITOR_TEST_INDEX
        inca
        sta GAME_ROUND
        tst LIFECYCLE_PAINT
        bne p3_vt_return
        lda VISITOR_TEST_INDEX
        cmpa #12
        blo p3_vt_idx_ok
        suba #12
        bra p3_vt_idx_mod
p3_vt_idx_mod
        cmpa #12
        bhs p3_vt_idx_sub
        bra p3_vt_idx_ok
p3_vt_idx_sub
        suba #12
        bra p3_vt_idx_mod
p3_vt_idx_ok
        sta P3_TEMP
        ldb #24
        mul
        ldx #DOOR_STATE
        leax d,x
        lda VISITOR_TEST_PHASE
        beq p3_vt_phase0
        cmpa #1
        lbeq p3_vt_phase1
        tst VISITOR_TEST_WAIT
        beq p3_vt_advance
        dec VISITOR_TEST_WAIT
        bne p3_vt_return
p3_vt_advance
        inc VISITOR_TEST_INDEX
        lda VISITOR_TEST_INDEX
        cmpa #PHASE3_VTEST_COUNT
        blo p3_vt_wrap_ok
        clr VISITOR_TEST_INDEX
p3_vt_wrap_ok
        clr VISITOR_TEST_PHASE
p3_vt_return
        rts
p3_vt_phase0
        lda P3_TEMP
        tsta
        bne p3_vt_p0_dec
        lda #12
p3_vt_p0_dec
        deca
        ldb #36
        mul
        addd #424
        cmpd #432
        blo p3_vt_p0_smod_ok
        subd #432
p3_vt_p0_smod_ok
        cmpd SCROLL_BYTE
        beq p3_vt_p0_centered
        tst SCROLL_REMAINING
        bne p3_vt_return
        tst P3_SCROLL_LOCKED
        bne p3_vt_return
        lda #2
        sta INPUT_MOVE_PENDING
        rts
p3_vt_p0_centered
        tst SCROLL_REMAINING
        bne p3_vt_return
        lda VISITOR_TEST_INDEX
        ldb #5
        mul
        ldy #p3_vtest_table
        leay d,y
        clr DOOR_OPEN_COOLDOWN
        tst 7,x
        beq p3_vt_no_dep_dec
        clr 7,x
        tst DEPOSITED_DOORS
        beq p3_vt_no_dep_dec
        dec DEPOSITED_DOORS
p3_vt_no_dep_dec
        clr TOTAL_DEPOSITS
        clr POSTER_THRESHOLD_INDEX
        ldu #RED_POSTER_QUEUE
        ldb #8
p3_vt_clr_poster
        clr ,u+
        decb
        bne p3_vt_clr_poster
        clr 5,x
        clr 12,x
        clr 13,x
        clr 14,x
        clr 17,x
        clr 22,x
        clr 23,x
        lda 3,y
        sta GAME_DIFFICULTY
        lda 4,y
        bita #$02
        bne p3_vt_spawn_bomb
        pshs a
        lda 0,y
        sta 8,x
        lda 1,y
        sta 10,x
        lda 2,y
        sta 9,x
        ldu #p3_behavior_flags
        lda a,u
        sta 11,x
        puls a
        bita #$01
        beq p3_vt_no_poster
        lda #3
        sta TOTAL_DEPOSITS
p3_vt_no_poster
        lda 4,y
        bita #4
        beq p3_vt_not_rescue
        lda 11,x
        anda #$F3
        ora #8
        sta 11,x
        lda 4,y
        bita #8
        beq p3_vt_not_rescue
        lda 11,x
        anda #$F7
        sta 11,x
p3_vt_not_rescue
        lda VISITOR_TEST_INDEX
        cmpa #20
        bne p3_vt_not_thief
        lda #$20
        sta 11,x
p3_vt_not_thief
        lda 4,y
        bita #$20
        beq p3_vt_regular_spawn
        clr 1,x
        clr 4,x
        clr 15,x
        lda #1
        sta VISITOR_TEST_PHASE
        rts
p3_vt_regular_spawn
        lda #4
        sta 1,x
        clr 5,x
        lda #8
        sta 16,x
        lda #10
        sta 6,x
        lda #1
        sta VISITOR_TEST_PHASE
        rts
p3_vt_spawn_bomb
        lda P3_TEMP
        inca
        sta BOMB_DOOR
        ldd #180
        std BOMB_FUSE
        clr BOMB_ANIM_TICK
        clr BOMB_ANIM_STEP
        clr 23,x
        lda #255
        sta BOMB_CACHE_STEP
        lda #PHASE3_BOMB_ACTIVE_ID
        sta 4,x
        lda #13
        sta 15,x
        lda #6
        sta 1,x
        clr 5,x
        lda #255
        sta 6,x
        lda #13
        lbsr game_sfx
        lda #180
        sta VISITOR_TEST_WAIT
        lda #1
        sta VISITOR_TEST_PHASE
        rts
p3_vt_phase1
        lda INPUT_EDGE
        bita #$20
        beq p3_vt_p1_check
        tst BOMB_DOOR
        bne p3_vt_clear_bomb
        clr 1,x
        clr 4,x
        clr 15,x
        clr 16,x
        clr 17,x
        clr FIRING_DOOR
        lbsr p3_compute_scroll_lock
        bra p3_vt_to_phase2
p3_vt_p1_check
        lda VISITOR_TEST_INDEX
        ldb #5
        mul
        ldy #p3_vtest_table
        leay d,y
        lda 4,y
        bita #$10
        beq p3_vt_no_auto_defuse
        tst BOMB_DOOR
        bne p3_vt_auto_defuse
        tst 1,x
        beq p3_vt_to_phase2
        rts
p3_vt_auto_defuse
        lda #8
        sta INPUT_ACTION_PENDING
p3_vt_no_auto_defuse
        lda 4,y
        bita #$20
        beq p3_vt_no_auto_impact
        lda #8
        sta INPUT_ACTION_PENDING
        bra p3_vt_to_phase2
p3_vt_no_auto_impact
        lda VISITOR_TEST_INDEX
        cmpa #19
        beq p3_vt_bomb_check
        lda 4,y
        bita #2
        beq p3_vt_p1_visitor
p3_vt_bomb_check
        tst BOMB_DOOR
        bne p3_vt_bomb_wait
        tst 1,x
        beq p3_vt_to_phase2
        rts
p3_vt_bomb_wait
        ; BOMB_FUSE owns the timeout; only an explicit skip clears it here.
        rts
p3_vt_clear_bomb
        clr BOMB_DOOR
        ldd #0
        std BOMB_FUSE
        clr 1,x
        clr 4,x
        clr 15,x
        clr 16,x
        clr 17,x
        clr 23,x
        bra p3_vt_to_phase2
p3_vt_p1_visitor
        tst 1,x
        bne p3_vt_p1_return
p3_vt_to_phase2
        lda #16
        sta VISITOR_TEST_WAIT
        lda #2
        sta VISITOR_TEST_PHASE
p3_vt_p1_return
        rts
        include "phase3_shutter_expanded.inc"
gameplay_used_end
        ifdef PHASE3
        fill $00,$FEF4-*
        jmp P3_FIRQ_VECTOR
        endc
        fill $00,$FEF7-*
        ; Preserve the fixed IRQ vector while page $34 is scoped.
        jmp $FE00
        ifdef PHASE3
        fill $00,$FFF6-*
        else
        fill $00,$FFF8-*
        endc
        ifdef PHASE3
        fdb $FEF4,IRQ_VECTOR,0,0,0
        else
        fdb IRQ_VECTOR,0,0,0
        endc


