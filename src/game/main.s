        pragma nodollarlocal,6809
        include "dp.inc"
        ifdef PHASE2
        include "phase2_core.inc"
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
        endc
        clr $FF9A
        clr $FF9F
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
        lda #4
        sta BACK_OWNER
        lbsr hydrate
        lbsr render_initial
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
        andcc #$EF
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
        lbsr phase2_refresh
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
        cmpx #GIME_PAR+5
        blo map_back_loop
        rts
hydrate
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
render_initial
        ldd SCROLL_BYTE
        std DRAW_SCROLL
        ldx #row_table
        stx ROW_TABLE_PTR
        lda #168
        sta ROWS_LEFT
        lbsr draw_rows
        ifdef PHASE2
        clr COMP_START
        lda #168
        sta COMP_END
        lda #1
        sta COMP_FORCE
        lbsr doors_active
        lbsr compose_doors
initial_hud
        lbsr hud_draw
        bcs initial_hud
        endc
        rts
vblank_irq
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
        include "scroll.s"
        ifdef PHASE2
        include "input.s"
        include "doors.s"
        include "compositor.s"
        include "hud.s"
        include "phase2_sprites.inc"
        include "phase2_hud.inc"
        endc
palette
        includebin "gime_palette.bin"
row_table
        include "rows.inc"
resident_end
        fill $00,$E000-*
