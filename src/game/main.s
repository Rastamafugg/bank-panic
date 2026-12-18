        pragma nodollarlocal,6809
        include "dp.inc"
        ifdef PHASE2
        ifdef PHASE3
        include "phase3_core.inc"
        include "phase3_game.inc"
        else
        include "phase2_core.inc"
        endc
        endc
        setdp $00
        org $C000
main_entry
        orcc #$50
timing_calibration_start
        nop
timing_trace_start
        nop
        nop
        nop
        nop
        nop
        nop
        nop
        nop
timing_trace_end
        nop
timing_calibration_end
        nop
        lds #STACK_TOP
        clr FRONT_OWNER
        lda #4
        sta BACK_OWNER
        lda #1
        sta SCROLL_DIR
        ldd #0
        std SCROLL_BYTE
        std VBLANK_COUNT
        std COMMIT_COUNT
        std HOLD_COUNT
        std MISSED_COMMIT_COUNT
        clr FRAME_READY
        clr ACTIVE
        clr PENDING
        clr SLICE
        ifdef PHASE2
        clr COMP_STAGE
        clr HUD_INDEX
        lbsr doors_init
        ifdef PHASE3
        lbsr phase3_expand_sprites
        ifdef PHASE5
        lbsr game_initialize_color_copy
        ldx #p5_reset_shadow
        ldy #AUDIO_OUTPUT
p5_shadow
        lda ,x+
        sta ,y+
        cmpy #AUDIO_OUTPUT+11
        blo p5_shadow
        endc
        lda #$34
        sta GIME_PAR+7
        jsr GAME_INIT
        ifdef PHASE6
        lda #15
        sta GIME_PAR+4
        jsr $8000
        lda #22
        sta GIME_PAR+4
        endc
        ldd #PHASE3_TELLER
        std TELLER_RENDER_PTR
        ldd #p3_ring_copy
        std RING_COPY_PTR
        lda #CORE_PAGE
        sta GIME_PAR+7
        endc
        endc
        clr $FF9A
        ifdef PHASE3
        lda #$80
        sta $FF9F
        clr RING_HOFF
        clr ACTIVE_HOFF
        clr PENDING_HOFF
        clr RING_BYTE
        clr FIRQ_STAGE
        clr EDGE_PENDING
        clr SCROLL_PACE
        clr P3_ADMIT
        clr P3_HUD_READY
        ldd #424
        std SCROLL_BYTE
        std DRAW_SCROLL
        std FRONT_SCROLL
        lda #$7C
        sta GIME_INIT0
        clr GIME_INIT1
        else
        clr $FF9F
        endc
        lda #$80
        sta $FF98
        lda #$7A               ; 225 lines, 128 bytes/line (256 px), 16 colors
        sta $FF99
        ldx #palette
        ldy #GIME_PALETTE
main_palette
        lda ,x+
        sta ,y+
        cmpy #GIME_PALETTE+16
        blo main_palette
        clr BACK_OWNER
        lbsr hydrate
        lbsr render_initial
        ifndef PHASE3
        lda #4
        sta BACK_OWNER
        lbsr hydrate
        lbsr render_initial
        endc
        lda #8
        sta GIME_PAR+5
        lda #$7E
        sta IRQ_VECTOR
        ldx #vblank_irq
        stx IRQ_VECTOR+1
        ldd #0
        std $FF9D
        lda #8
        sta GIME_IRQ
        lda GIME_IRQ
        lda #$A5
        sta RUNTIME_READY
main_ready
        ifdef PHASE3
        andcc #$AF
        else
        andcc #$EF
        endc
main_wait
        ifdef PHASE2
        tst FRAME_READY
        bne main_wait
        endc
        tst PENDING
        beq main_wait
        clr PENDING
slice_begin
        nop
slice_trace_start
        nop
        inc ACTIVE
        ifdef PHASE2
        ifdef PHASE3
        lbsr phase3_refresh
        ifdef PHASE5
        ldd GIME_PAR+2
        pshs d
        ldd #$1213
        std GIME_PAR+2
        jsr AUDIO_SERVICE
        puls d
        std GIME_PAR+2
        endc
        else
        lbsr phase2_refresh
        endc
        else
        tst SLICE
        bne slice_continue
        lbsr advance_scroll
        lbsr map_back
        ldx #row_table
        stx ROW_TABLE_PTR
slice_continue
        lda #42
        sta ROWS_LEFT
        lbsr draw_rows
        inc SLICE
        lda SLICE
        cmpa #4
        blo slice_done
        clr SLICE
        inc FRAME_READY
        endc
slice_done
        clr ACTIVE
slice_trace_end
        nop
slice_end
        bra main_wait
advance_scroll
        ldd SCROLL_BYTE
        tst SCROLL_DIR
        bmi advance_backwards
        addd #1
        cmpd #432
        blo advance_store
        ldd #0
        bra advance_store
advance_backwards
        subd #1
        bpl advance_store
        ldd #431
advance_store
        std SCROLL_BYTE
        std DRAW_SCROLL
        rts
map_back
        ldx #GIME_PAR+1
        lda BACK_OWNER
map_back_loop
        sta ,x+
        inca
        ifdef PHASE3
        cmpx #GIME_PAR+4
        else
        cmpx #GIME_PAR+5
        endc
        blo map_back_loop
        rts
hydrate
        ifdef PHASE3
        lbra p3_hydrate
        else
        lbsr map_back
        ldx #$2000
        lda #CHROME_STAGE_BASE
hydrate_page
        pshs a
        sta GIME_PAR+5
        ldu #$A000
hydrate_word
        ldd ,u++
        std ,x++
        cmpu #$C000
        blo hydrate_word
        puls a
        inca
        cmpa #CHROME_STAGE_BASE+4
        blo hydrate_page
        ldx #$9000
        lda #$A5
        tst BACK_OWNER
        beq hydrate_guard
        lda #$5A
hydrate_guard
        sta ,x+
        cmpx #$A000
        blo hydrate_guard
        ldx #$9000
hydrate_bottom
        clr ,x+
        cmpx #$9080
        blo hydrate_bottom
        rts
        endc
render_initial
        ldd SCROLL_BYTE
        std DRAW_SCROLL
        ldx #row_table
        stx ROW_TABLE_PTR
        ifdef PHASE3
        lda #160
        else
        lda #168
        endc
        sta ROWS_LEFT
        lbsr draw_rows
        ifdef PHASE2
        clr COMP_START
        lda #168
        sta COMP_END
        lda #1
        sta COMP_FORCE
        lbsr doors_active
        ifdef PHASE3
        ldu #DOOR_STATE
        ldx #DOOR_RENDER_STATE
initial_latch_doors
        ldd ,u++
        std ,x++
        cmpx #DOOR_RENDER_STATE+288
        blo initial_latch_doors
        endc
        lbsr compose_doors
initial_hud
        lbsr hud_draw
        bcs initial_hud
        ifdef PHASE3
        lda #1
        sta P3_HUD_READY
        endc
        endc
        rts
vblank_irq
        ifdef PHASE3
        lbra p3_vblank
        else
        lda GIME_IRQ
        bita #8
        beq vblank_done
        ldd VBLANK_COUNT
        addd #1
        std VBLANK_COUNT
        tst ACTIVE
        beq vblank_not_late
        ldd MISSED_COMMIT_COUNT
        addd #1
        std MISSED_COMMIT_COUNT
        ifdef PHASE2
        bra vblank_hold
        endc
vblank_not_late
        tst FRAME_READY
        beq vblank_hold
        clr FRAME_READY
        lda BACK_OWNER
        ldb FRONT_OWNER
        sta FRONT_OWNER
        stb BACK_OWNER
        ldb #0
        lsla
        lsla
        std $FF9D
        ldd DRAW_SCROLL
        std FRONT_SCROLL
        ifdef PHASE3
        tst GAME_STATE
        bne owner_scroll_done
        tst LIFECYCLE_PAINT
        bne owner_scroll_done
        endc
        tst FRONT_OWNER
        bne owner_b_scroll
        std OWNER_SCROLL_A
        bra owner_scroll_done
owner_b_scroll
        std OWNER_SCROLL_B
owner_scroll_done
        ldd COMMIT_COUNT
        addd #1
        std COMMIT_COUNT
frame_publish
        bra vblank_pending
vblank_hold
        ldd HOLD_COUNT
        addd #1
        std HOLD_COUNT
vblank_pending
        inc PENDING
vblank_done
        rti
        endc
        include "scroll.s"
        ifdef PHASE2
        include "input.s"
        include "doors.s"
        include "compositor.s"
        include "hud.s"
        ifdef PHASE3
        include "phase3_render.s"
        include "phase3_address.s"
        include "phase3_ring.s"
        include "phase3_sprites.inc"
SHUTTER_OPENING_IDS equ PHASE3_SHUTTER_OPENING_IDS
SHUTTER_OPENING_DURATIONS equ PHASE3_SHUTTER_OPENING_DURATIONS
SHUTTER_CLOSING_IDS equ PHASE3_SHUTTER_CLOSING_IDS
SHUTTER_CLOSING_DURATIONS equ PHASE3_SHUTTER_CLOSING_DURATIONS
        else
        include "phase2_sprites.inc"
        include "phase2_hud.inc"
        endc
        endc
palette
        includebin "gime_palette.bin"
row_table
        include "rows.inc"
        ifdef PHASE5
p5_reset_shadow
        fcb $ff,$ff,$9f,$ff,$ff,$bf,$ff,$ff,$df,$ff,$ff
        include "game_colors.s"
        endc
resident_end
        ifdef PHASE3
        fill $00,P3_FIRQ_VECTOR-*
        jmp p3_timer_firq
        endc
        fill $00,$E000-*
