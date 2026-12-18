; Single-owner circular hallway. Only the two entering bytes are streamed.
p3_hydrate
        clr SLIVER_Y
p3_hydrate_row
        lda SLIVER_Y
        lsra
        lsra
        lsra
        lsra
        lsra
        lsra
        adda #CHROME_STAGE_BASE
        sta GIME_PAR+5
        lda SLIVER_Y
        anda #63
        ldb #128
        mul
        addd #$A000
        tfr d,u
        lda SLIVER_Y
        cmpa #64
        blo p3_hydrate_chrome_source
        cmpa #192
        bhs p3_hydrate_chrome_source
        lda #$27
        sta GIME_PAR+5
        ldu #$BF80
p3_hydrate_chrome_source
        lda SLIVER_Y
        clrb
        lbsr p3_address
        ldy #64
p3_hydrate_word
        ldd ,u++
        std ,x++
        leay -1,y
        bne p3_hydrate_word
        ldy #64
        ldd #0
p3_hydrate_hidden
        std ,x++
        leay -1,y
        bne p3_hydrate_hidden
        inc SLIVER_Y
        lda SLIVER_Y
        cmpa #224
        blo p3_hydrate_row
        lda #7
        sta GIME_PAR+1
        ldx #$2000
        ldd #0
p3_hydrate_black
        std ,x++
        cmpx #$2100
        blo p3_hydrate_black
        lda #$A5
p3_hydrate_guard
        sta ,x+
        cmpx #$4000
        blo p3_hydrate_guard
        rts

p3_draw_rows
        lda GIME_PAR+5
        pshs a
p3_draw_row
        ldx ROW_TABLE_PTR
        lda ,x+
        sta GIME_PAR+5
        ldd ,x++
        addd DRAW_SCROLL
        tfr d,u
        ldd ,x++
        stx ROW_TABLE_PTR
        lbsr p3_packed_ring
        lda GIME_PAR+1
        anda #7
        cmpa #1
        bne p3_draw_lower_band
        tfr x,d
        cmpa #$38
        blo p3_draw_regular
        cmpa #$3A
        lblo p3_draw_solid
p3_draw_lower_band
        cmpa #6
        bne p3_draw_regular
        tfr x,d
        cmpa #$30
        lbhs p3_draw_solid
p3_draw_regular
        ldd #0
        std -8,x
        std -6,x
        std -4,x
        std -2,x
        std 112,x
        std 114,x
        std 116,x
        std 118,x
        ifdef PHASE5
        ; Eight bytes per pair of pulls. U is discarded at the next row.
        include "phase5_row.inc"
        else
        ldd 0,u
        std 0,x
        ldd 2,u
        std 2,x
        ldd 4,u
        std 4,x
        ldd 6,u
        std 6,x
        ldd 8,u
        std 8,x
        ldd 10,u
        std 10,x
        ldd 12,u
        std 12,x
        ldd 14,u
        std 14,x
        ldd 16,u
        std 16,x
        ldd 18,u
        std 18,x
        ldd 20,u
        std 20,x
        ldd 22,u
        std 22,x
        ldd 24,u
        std 24,x
        ldd 26,u
        std 26,x
        ldd 28,u
        std 28,x
        ldd 30,u
        std 30,x
        ldd 32,u
        std 32,x
        ldd 34,u
        std 34,x
        ldd 36,u
        std 36,x
        ldd 38,u
        std 38,x
        ldd 40,u
        std 40,x
        ldd 42,u
        std 42,x
        ldd 44,u
        std 44,x
        ldd 46,u
        std 46,x
        ldd 48,u
        std 48,x
        ldd 50,u
        std 50,x
        ldd 52,u
        std 52,x
        ldd 54,u
        std 54,x
        ldd 56,u
        std 56,x
        ldd 58,u
        std 58,x
        ldd 60,u
        std 60,x
        ldd 62,u
        std 62,x
        ldd 64,u
        std 64,x
        ldd 66,u
        std 66,x
        ldd 68,u
        std 68,x
        ldd 70,u
        std 70,x
        ldd 72,u
        std 72,x
        ldd 74,u
        std 74,x
        ldd 76,u
        std 76,x
        ldd 78,u
        std 78,x
        ldd 80,u
        std 80,x
        ldd 82,u
        std 82,x
        ldd 84,u
        std 84,x
        ldd 86,u
        std 86,x
        ldd 88,u
        std 88,x
        ldd 90,u
        std 90,x
        ldd 92,u
        std 92,x
        ldd 94,u
        std 94,x
        ldd 96,u
        std 96,x
        ldd 98,u
        std 98,x
        ldd 100,u
        std 100,x
        ldd 102,u
        std 102,x
        ldd 104,u
        std 104,x
        ldd 106,u
        std 106,x
        ldd 108,u
        std 108,x
        ldd 110,u
        std 110,x
        endc
p3_draw_row_done
        dec ROWS_LEFT
        lbne p3_draw_row
        puls a
        sta GIME_PAR+5
        rts
p3_draw_solid
        tfr x,d
        clrb
        tfr d,x
        ifdef PHASE5
        ; Fill both halves of the solid boundary without 128 auto-increments.
        ldd #$2222
        leax 16,x
        ldy #8
p5_fill_boundary
        include "phase5_solid.inc"
        leax 32,x
        leay -1,y
        bne p5_fill_boundary
        leax -272,x
        else
        ldy #16
        ldd #$2222
p3_draw_solid_words
        std ,x++
        std ,x++
        std ,x++
        std ,x++
        std ,x++
        std ,x++
        std ,x++
        std ,x++
        leay -1,y
        bne p3_draw_solid_words
        leax -256,x
        endc
        ldd #0
        std ,x
        std 2,x
        std 4,x
        std 6,x
        std 120,x
        std 122,x
        std 124,x
        std 126,x
        ifdef PHASE5
        lbra p3_draw_row_done
        else
        bra p3_draw_row_done
        endc

p3_stationary_refresh
        clr P3_ADMIT
        clr COUNTER_DEFER
        lda COMP_STAGE
        cmpa #4
        lbeq phase3_counter_stage
        cmpa #2
        lbeq phase2_doors
        cmpa #3
        lbeq phase2_hud
        cmpa #1
        lbeq p3_repaint
        clr SCROLLING
        lda #1
        sta P3_ADMIT
        lbra phase2_no_move

; A complete repaint is required only at boot/restoration or a diagnostic
; world-coordinate reset. Hardware movement never enters this path.
p3_repaint
        tst SLICE
        bne p3_repaint_rows
        clr TELLER_HEAD_ID
        clr TELLER_HAND_ID
        clr RING_HOFF
        clr ACTIVE_HOFF
        clr PENDING_HOFF
        clr RING_BYTE
p3_repaint_rows
        lda #20
        sta ROWS_LEFT
        lbsr p3_draw_rows
        inc SLICE
        lda SLICE
        cmpa #8
        blo p3_repaint_return
        clr SLICE
        lda #2
        sta COMP_STAGE
p3_repaint_return
        rts

p3_scroll_idle
        andcc #$FE
        rts
p3_scroll_refresh
        tst P3_HUD_READY
        lbeq p3_scroll_idle
        tst SCROLL_REMAINING
        bne p3_scroll_wait
        tst P3_SCROLL_LOCKED
        bne p3_scroll_idle
        lda INPUT_HELD
        anda #3
        bne p3_move_input
        lda INPUT_MOVE_PENDING
p3_move_input
        cmpa #1
        beq p3_move_left
        cmpa #2
        lbne p3_scroll_idle
        lda #1
        bra p3_move_begin
p3_move_left
        lda #$FF
p3_move_begin
        sta SCROLL_DIR
        ; Closed-door impacts cannot enter the moving sliver cache.
        ldx #DOOR_STATE
p3_move_clear_impact
        lda 1,x
        beq p3_move_closed_impact
        cmpa #4
        bne p3_move_impact_next
p3_move_closed_impact
        tst 23,x
        beq p3_move_impact_next
        clr 23,x
        clr 4,x
        clr 15,x
p3_move_impact_next
        leax DOOR_STATE_BYTES,x
        cmpx #DOOR_STATE+12*DOOR_STATE_BYTES
        blo p3_move_clear_impact
        ; An interrupted band belongs to the old DRAW_SCROLL. Never resume it.
        lda COMP_STAGE
        beq p3_move_clean
        cmpa #4
        bne p3_move_dirty_door
        ldb COUNTER_INDEX
        cmpb #12
        bhs p3_move_dirty_door
        ldx #COUNTER_OWNER_A
        lda #$FF
        sta b,x
p3_move_dirty_door
        ldb COMP_DOOR_IDX
        cmpb #12
        bhs p3_move_clean
        lslb
        lslb
        ldx #OWNER_DOOR_A
        lda #$FF
        sta b,x
p3_move_clean
        clr COMP_STAGE
        clr COMP_PASS
        clr COMP_BAND
        clr P3_ADMIT
        clr INPUT_MOVE_PENDING
        lda #36
        sta SCROLL_REMAINING
        lda #3
        suba SCROLL_SPEED_OPT
        sta SCROLL_PACE
p3_scroll_wait
        dec SCROLL_PACE
        lbne p3_scroll_pause
        lda #3
        suba SCROLL_SPEED_OPT
        sta SCROLL_PACE
        ldd SCROLL_BYTE
        tst SCROLL_DIR
        bmi p3_scroll_left
        addd #2
        cmpd #432
        blo p3_right_world
        subd #432
p3_right_world
        std SCROLL_BYTE
        std DRAW_SCROLL
        addd #110
        cmpd #432
        blo p3_right_source
        subd #432
p3_right_source
        std SLIVER_WORLD
        lda RING_HOFF
        inca
        anda #127
        sta RING_HOFF
        lsla
        sta RING_BYTE
        adda #118
        sta SLIVER_COLUMN
        lda RING_BYTE
        adda #6
        sta EDGE_COLUMN
        lda RING_BYTE
        adda #126
        bra p3_scroll_prepare
p3_scroll_left
        subd #2
        bpl p3_left_source
        addd #432
p3_left_source
        std SCROLL_BYTE
        std DRAW_SCROLL
        std SLIVER_WORLD
        lda RING_HOFF
        deca
        anda #127
        sta RING_HOFF
        lsla
        sta RING_BYTE
        adda #8
        sta SLIVER_COLUMN
        lda RING_BYTE
        adda #120
        sta EDGE_COLUMN
        lda RING_BYTE
p3_scroll_prepare
        lbsr p3_clear_edge
        lbsr p3_stream_sliver
        lda #1
        sta TELLER_STEP
        lbsr PHASE3_TELLER
        clr TELLER_STEP
        lbsr doors_active
        lda RING_HOFF
        sta PENDING_HOFF
        lda #1
        sta EDGE_PENDING
        sta FRAME_READY
        lda SCROLL_REMAINING
        suba #2
        sta SCROLL_REMAINING
        lda SLIVER_LEFT
        cmpa #24
        bhs p3_scroll_hud
        ldu SLIVER_PTR
        lda 15,u
        beq p3_scroll_hud
        cmpa #12
        beq p3_scroll_hud
p3_scroll_busy
        orcc #1
        rts
p3_scroll_pause
        lbsr PHASE3_TELLER
        lbsr doors_active
p3_scroll_hud
        jsr PHASE3_HUD_MOTION
        bra p3_scroll_busy
p3_clear_edge
        pshs d,x,y
        tfr a,b
        lda GIME_PAR+1
        pshs a
        lda #1
        sta GIME_PAR+1
        lda #$20
        tfr d,x
        ldd #0
        lbsr p3_zero_column_26
        inc GIME_PAR+1
        lbsr p3_zero_column_0
        inc GIME_PAR+1
        lbsr p3_zero_column_0
        inc GIME_PAR+1
        lbsr p3_zero_column_0
        inc GIME_PAR+1
        lbsr p3_zero_column_0
        inc GIME_PAR+1
        lbsr p3_zero_column_first22
        puls a
        sta GIME_PAR+1
        puls d,x,y,pc

p3_stream_sliver
        ldx #SLIVER_BUFFER
        ifdef PHASE5
        ldd SLIVER_WORLD
        addd #$A000
        tfr d,u
        jsr $9500
        else
        lda #8
        sta GIME_PAR+5
        ldd SLIVER_WORLD
        addd #$A000
        tfr d,u
        lda #15
        sta SLIVER_Y
        ldy #160
p3_sliver_background
        ldd ,u
        std ,x++
        leau 544,u
        leay -1,y
        beq p3_sliver_background_done
        dec SLIVER_Y
        bne p3_sliver_background
        inc GIME_PAR+5
        ldd SLIVER_WORLD
        addd #$A000
        tfr d,u
        lda #15
        sta SLIVER_Y
        bra p3_sliver_background
p3_sliver_background_done
        endc
        ldx #SLIVER_BUFFER
        ldd #$2222
        std ,x
        std 2,x
        std 304,x
        std 306,x
        std 308,x
        std 310,x
        std 312,x
        std 314,x
        std 316,x
        std 318,x
        ldd SLIVER_WORLD
        clr SLIVER_DOOR
p3_sliver_divide
        cmpd #36
        blo p3_sliver_found
        subd #36
        inc SLIVER_DOOR
        bra p3_sliver_divide
p3_sliver_found
        stb SLIVER_LEFT
        lda SLIVER_DOOR
        ldb #24
        mul
        addd #DOOR_STATE
        std SLIVER_PTR
        tfr d,u
        ldb SLIVER_LEFT
        cmpb #24
        lbhs p3_sliver_ready
        lda 15,u
        lbeq p3_sliver_money
        cmpa #12
        lbeq p3_sliver_money
        ; Live slivers can span multiple shutter states. Stationary rendering
        ; must replace the complete visible door; closed slivers retain dirt.
        ldx #OWNER_DOOR_A
        ldb SLIVER_DOOR
        lslb
        lslb
        lda #$FF
        sta b,x
        clr SLIVER_TABLE
        ldx #P3_SHUTTER_OPAQUE
        ldb 15,u
        lda b,x
        cmpa SLIVER_LEFT
        bhi p3_sliver_need_visitor
        inc SLIVER_TABLE
        lda 15,u
        bra p3_sliver_visitor
p3_sliver_need_visitor
        lda 4,u
        bne p3_sliver_visitor
        lda #13
p3_sliver_visitor
        lbsr p3_sliver_source
        ldx #SLIVER_BUFFER+16
        ldy #112
p3_sliver_opaque_row
        ldd ,u
        std ,x++
        leau 24,u
        leay -1,y
        bne p3_sliver_opaque_row
        ldu SLIVER_PTR
        tst SLIVER_TABLE
        bne p3_sliver_muzzle
        lda 15,u
        cmpa #6
        beq p3_sliver_open_pose
        cmpa #13
        bne p3_sliver_overlay
p3_sliver_open_pose
        lda 4,u
        jsr PHASE3_OPEN_OVERLAY
        bcc p3_sliver_muzzle
p3_sliver_overlay
        lda 15,u
        lbsr p3_sliver_source
        ldx #SLIVER_BUFFER+16
        ldy #P3_ALPHA_MASK+128
        lda #112
        sta SLIVER_Y
p3_sliver_shutter_row
        lbsr p3_sliver_merge
        leau 24,u
        leax 2,x
        dec SLIVER_Y
        bne p3_sliver_shutter_row
p3_sliver_muzzle
        ldu SLIVER_PTR
        lda 1,u
        cmpa #7
        bne p3_sliver_money
        lda 23,u
        beq p3_sliver_muzzle_zero
        lda #1
p3_sliver_muzzle_zero
        ldb #3
        mul
        ldu #PHASE3_MUZZLE_TABLE
        leau d,u
        lda ,u
        sta GIME_PAR+5
        ldd 1,u
        addb SLIVER_LEFT
        adca #0
        tfr d,u
        ldx #SLIVER_BUFFER+96
        ldy #P3_ALPHA_MASK+128
        lda #16
        sta SLIVER_Y
p3_sliver_muzzle_row
        lbsr p3_sliver_merge
        leau 24,u
        leax 2,x
        dec SLIVER_Y
        bne p3_sliver_muzzle_row
p3_sliver_money
        ldu SLIVER_PTR
        tst 7,u
        beq p3_sliver_ready
        lda SLIVER_LEFT
        cmpa #8
        bhs p3_sliver_ready
        lda #184
        ldb 22,u
        beq p3_sliver_bag_y
        lda #180
        cmpb #6
        bls p3_sliver_bag_y
        lda #176
p3_sliver_bag_y
        suba #56
        ldb #2
        mul
        addd #SLIVER_BUFFER
        tfr d,x
        ldu #PHASE3_HUD_TABLE+PHASE3_HUD_COUNTER_BAG*8
        lda ,u
        sta GIME_PAR+5
        ldd 1,u
        addb SLIVER_LEFT
        adca #0
        tfr d,u
        ldy #24
p3_sliver_bag_row
        ldd ,u
        std ,x++
        leau 8,u
        leay -1,y
        bne p3_sliver_bag_row
p3_sliver_ready
        ; The entering column is still part of the displayed black border.
        ; Publish it with HOFF in VBLANK, before the hallway reaches the beam.
        rts
p3_sliver_publish
        lda #1
        sta GIME_PAR+1
        lda #$20
        ldb SLIVER_COLUMN
        tfr d,x
        ldu #SLIVER_BUFFER+4
        lbsr p3_copy_column_26
        inc GIME_PAR+1
        lbsr p3_copy_column_0
        inc GIME_PAR+1
        lbsr p3_copy_column_0
        inc GIME_PAR+1
        lbsr p3_copy_column_0
        inc GIME_PAR+1
        lbsr p3_copy_column_0
        inc GIME_PAR+1
        lbsr p3_copy_column_first22
        rts
p3_sliver_source
        ldb #3
        mul
        ldu #PHASE3_EXPANDED_TABLE
        leau d,u
        lda ,u
        sta GIME_PAR+5
        ldd 1,u
        addb SLIVER_LEFT
        adca #0
        tfr d,u
        rts
p3_sliver_merge
        ldd ,u
        beq p3_sliver_merge_done
        bita #$F0
        beq p3_sliver_merge_slow
        bita #$0F
        beq p3_sliver_merge_slow
        bitb #$F0
        beq p3_sliver_merge_slow
        bitb #$0F
        beq p3_sliver_merge_slow
        std ,x
        rts
p3_sliver_merge_slow
        lda ,u
        lda a,y
        anda ,x
        ora ,u
        sta ,x
        lda 1,u
        lda a,y
        anda 1,x
        ora 1,u
        sta 1,x
p3_sliver_merge_done
        rts
p3_build_alpha_masks
        ldx #P3_ALPHA_MASK+128
        clrb
p3_build_alpha_mask
        clra
        bitb #$F0
        bne p3_alpha_mask_high
        ora #$F0
p3_alpha_mask_high
        bitb #15
        bne p3_alpha_mask_low
        ora #15
p3_alpha_mask_low
        sta b,x
        incb
        bne p3_build_alpha_mask
        rts
p3_vblank
        lda GIME_IRQ
        bita #8
        lbeq p3_vblank_done
        lda #$80
        sta $FF9F
        clr FIRQ_STAGE
        clr GIME_FIRQ
        tst GAME_STATE
        bne p3_vblank_clocked
        tst LIFECYCLE_PAINT
        bne p3_vblank_clocked
        lda #92
        sta $FF95
        clr $FF94
        lda GIME_FIRQ
        lda #$20
        sta GIME_FIRQ
p3_vblank_clocked
        nop
        ldd VBLANK_COUNT
        addd #1
        std VBLANK_COUNT
        tst ACTIVE
        beq p3_vblank_latch
        ldd MISSED_COMMIT_COUNT
        addd #1
        std MISSED_COMMIT_COUNT
        bra p3_vblank_hold
p3_vblank_latch
        tst GAME_STATE
        bne p3_vblank_card
        tst LIFECYCLE_PAINT
        bne p3_vblank_card
        tst FRAME_READY
        beq p3_vblank_hold
        lda PENDING_HOFF
        sta ACTIVE_HOFF
        ldd DRAW_SCROLL
        std FRONT_SCROLL
        std OWNER_SCROLL_A
        bra p3_vblank_commit
p3_vblank_card
        clr ACTIVE_HOFF
        tst FRAME_READY
        beq p3_vblank_hold
p3_vblank_commit
        clr FRAME_READY
        ldd COMMIT_COUNT
        addd #1
        std COMMIT_COUNT
frame_publish_hven
        bra p3_vblank_arm
p3_vblank_hold
        ldd HOLD_COUNT
        addd #1
        std HOLD_COUNT
p3_vblank_arm
        tst GAME_STATE
        bne p3_vblank_pending
        tst LIFECYCLE_PAINT
        bne p3_vblank_pending
        tst EDGE_PENDING
        beq p3_vblank_pending
        clr EDGE_PENDING
        lda EDGE_COLUMN
        lbsr p3_clear_edge
        lda GIME_PAR+1
        pshs a
        lbsr p3_sliver_publish
        puls a
        sta GIME_PAR+1
p3_vblank_pending
        inc PENDING
p3_vblank_done
        rti
p3_timer_firq
        pshs a
        lda GIME_FIRQ
        tst FIRQ_STAGE
        bne p3_timer_bottom
        lda ACTIVE_HOFF
        ora #$80
p3_timer_top_write
        sta $FF9F
        lda #154
        sta $FF95
        clr $FF94
        inc FIRQ_STAGE
        puls a
        rti
p3_timer_bottom
        lda #$80
p3_timer_bottom_write
        sta $FF9F
        clr GIME_FIRQ
        clr $FF95
        clr $FF94
        puls a
        rti
p3_copy_column_0
        pulu d
        std 0,x
        pulu d
        std 256,x
        pulu d
        std 512,x
        pulu d
        std 768,x
        pulu d
        std 1024,x
        pulu d
        std 1280,x
        pulu d
        std 1536,x
        pulu d
        std 1792,x
p3_copy_column_8
        pulu d
        std 2048,x
        pulu d
        std 2304,x
        pulu d
        std 2560,x
        pulu d
        std 2816,x
        pulu d
        std 3072,x
        pulu d
        std 3328,x
        pulu d
        std 3584,x
        pulu d
        std 3840,x
p3_copy_column_16
        pulu d
        std 4096,x
        pulu d
        std 4352,x
        pulu d
        std 4608,x
        pulu d
        std 4864,x
        pulu d
        std 5120,x
        pulu d
        std 5376,x
        pulu d
        std 5632,x
        pulu d
        std 5888,x
p3_copy_column_24
        pulu d
        std 6144,x
        pulu d
        std 6400,x
p3_copy_column_26
        pulu d
        std 6656,x
        pulu d
        std 6912,x
        pulu d
        std 7168,x
        pulu d
        std 7424,x
        pulu d
        std 7680,x
        pulu d
        std 7936,x
        rts
p3_zero_column_0
        std 0,x
        std 256,x
        std 512,x
        std 768,x
        std 1024,x
        std 1280,x
        std 1536,x
        std 1792,x
p3_zero_column_8
        std 2048,x
        std 2304,x
        std 2560,x
        std 2816,x
        std 3072,x
        std 3328,x
        std 3584,x
        std 3840,x
p3_zero_column_16
        std 4096,x
        std 4352,x
        std 4608,x
        std 4864,x
        std 5120,x
        std 5376,x
        std 5632,x
        std 5888,x
p3_zero_column_24
        std 6144,x
        std 6400,x
p3_zero_column_26
        std 6656,x
        std 6912,x
        std 7168,x
        std 7424,x
        std 7680,x
        std 7936,x
        rts
p3_zero_column_first22
        ldy #22
p3_zero_first22_row
        std ,x
        leax 256,x
        leay -1,y
        bne p3_zero_first22_row
        rts
p3_copy_column_first22
        ldy #22
p3_copy_first22_row
        pulu d
        std ,x
        leax 256,x
        leay -1,y
        bne p3_copy_first22_row
        rts
