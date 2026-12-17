        ifdef PHASE3
draw_rows
        lbra p3_draw_rows
        else
; Every source row is contiguous: 432 circular bytes + 112-byte repeat.
; Phase 3 masks its bounded strip call: runtime callers draw at most 41 rows,
; and the complete refresh must finish below 27,000 cycles, before the next IRQ.
; The 168-row boot call already runs masked. Phase 1/2 keep per-row IRQ windows.
; Restore S before unmasking in either path.
draw_rows
        ifdef PHASE3
        orcc #$50
        sts SAVED_S
        endc
        lda GIME_PAR+5
        sta SAVED_PAR
draw_row
        ldx ROW_TABLE_PTR
        lda ,x+
        sta GIME_PAR+5
        ldd ,x++
        addd DRAW_SCROLL
        tfr d,u
        ldy ,x++
        stx ROW_TABLE_PTR
        ldd ,u
        std ,y
        ldd 2,u
        std 2,y
        leau 106,u
        ifndef PHASE3
        orcc #$50
        sts SAVED_S
        endc
        leas 112,y
        include "blast.inc"
        ifndef PHASE3
        lds SAVED_S
        tst RUNTIME_READY
        beq draw_still_booting
        andcc #$EF
        endc
draw_still_booting
        dec ROWS_LEFT
        lbne draw_row
        lda SAVED_PAR
        sta GIME_PAR+5
        ifdef PHASE3
        lds SAVED_S
; Resident code is RAM. Boot retains the mask; main_ready enables IRQs here.
draw_irq_restore
        andcc #$FF
        endc
        rts
        endc
