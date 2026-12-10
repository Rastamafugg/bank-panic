; Transactions latch scroll/state until every bounded strip, door and HUD pass finishes.
phase2_refresh
        lbsr input_scan
        lda COMP_STAGE
        cmpa #1
        lbeq phase2_strip
        cmpa #2
        lbeq phase2_doors
        cmpa #3
        lbeq phase2_hud
        clr SCROLLING
        tst SCROLL_REMAINING
        bne phase2_glide
        clr SCROLL_DIR
        lda INPUT_HELD
        anda #3
        cmpa #1
        beq phase2_left
        cmpa #2
        bne phase2_no_move
        lda #1
        bra phase2_move
phase2_left
        lda #$FF
phase2_move
        sta SCROLL_DIR
        lda #36
        sta SCROLL_REMAINING
phase2_glide
        inc SCROLLING
        ldb SCROLL_SPEED_OPT
        ldx #scroll_steps
        lda b,x
        cmpa SCROLL_REMAINING
        bls phase2_step_ready
        lda SCROLL_REMAINING
phase2_step_ready
        sta SCROLL_STEP
        ldb SCROLL_REMAINING
        pshs a
        subb ,s+
        stb SCROLL_REMAINING
        ldd SCROLL_BYTE
        tst SCROLL_DIR
        bmi phase2_reverse
        addb SCROLL_STEP
        adca #0
        cmpd #432
        blo phase2_store
        subd #432
        bra phase2_store
phase2_reverse
        subb SCROLL_STEP
        sbca #0
        bpl phase2_store
        addd #432
phase2_store
        std SCROLL_BYTE
phase2_no_move
        ldd SCROLL_BYTE
        std DRAW_SCROLL
        lbsr map_back
        lbsr doors_update
        clr COMP_DOOR_IDX
        clr COMP_PASS
        clr COMP_BAND
        clr HUD_INDEX
        clr HUD_STRIP_DONE
        clr COMP_FORCE
        lda #2
        sta COMP_STAGE
        tst SCROLLING
        bne phase2_start_scroll
        ldd OWNER_SCROLL_A
        tst BACK_OWNER
        beq phase2_owner_scroll
        ldd OWNER_SCROLL_B
phase2_owner_scroll
        cmpd DRAW_SCROLL
        beq phase2_doors
phase2_start_scroll
        inc SCROLLING
        inc COMP_FORCE
        lda #1
        sta COMP_STAGE
        clr SLICE
        ldx #row_table
        stx ROW_TABLE_PTR
phase2_strip
        lda #28
        sta ROWS_LEFT
        lbsr draw_rows
        tst HUD_STRIP_DONE
        bne phase2_strip_hud_done
        lbsr hud_draw_strip
        bcs phase2_strip_hud_done
        inc HUD_STRIP_DONE
phase2_strip_hud_done
        inc SLICE
        lda SLICE
        cmpa #6
        blo phase2_return
        clr SLICE
        lda #2
        sta COMP_STAGE
        ; A fixture can dirty more HUD cells than the six strip passes cover.
        ; Defer that remainder rather than stacking a full HUD pass here.
        tst HUD_STRIP_DONE
        beq phase2_return
        ; An opaque/alpha band needs its own refresh after the final strip.
        ; Closed doors only require cache scans, so the idle corridor commits
        ; in exactly six refreshes, including the interleaved HUD work.
        ldx #DOOR_STATE
phase2_strip_poses
        lda 15,x
        beq phase2_strip_pose_next
        cmpa #12
        bne phase2_return
phase2_strip_pose_next
        leax DOOR_STATE_BYTES,x
        cmpx #DOOR_STATE+12*DOOR_STATE_BYTES
        blo phase2_strip_poses
        bra phase2_doors
phase2_return
        rts
phase2_doors
        lbsr compose_step
        bcs phase2_return
        lda #3
        sta COMP_STAGE
phase2_hud
        tst HUD_STRIP_DONE
        bne phase2_publish
        lbsr hud_draw
        bcs phase2_return
phase2_publish
        clr COMP_STAGE
        inc FRAME_READY
        rts
scroll_steps
        fcb 3,6,12

; Boot uses the identical door passes without refresh pacing while IRQs are masked.
compose_doors
        clr COMP_DOOR_IDX
        clr COMP_PASS
        clr COMP_BAND
compose_boot_loop
        lbsr compose_step
        bcs compose_boot_loop
        rts

; Carry means one bounded band ran; clear means all twelve cache entries are done.
compose_step
        lda COMP_DOOR_IDX
        cmpa #12
        lbhs compose_complete
        sta DOOR_INDEX
        ldb #4
        mul
        ldx #OWNER_DOOR_A
        tst BACK_OWNER
        beq compose_cache
        ldx #OWNER_DOOR_B
compose_cache
        leax d,x
        stx COMP_CACHE
        lda COMP_DOOR_IDX
        ldb #DOOR_STATE_BYTES
        mul
        ldx #DOOR_STATE
        leax d,x
        stx DOOR_PTR
        ldd 20,x
        subd DRAW_SCROLL
        cmpd #$FFE8
        bge compose_normalized
        addd #432
compose_normalized
        std DOOR_X
        cmpd #112
        lbge compose_next
        clr CLIP_LEFT
        tsta
        bpl compose_positive
        negb
        stb CLIP_LEFT
        ldb #0
compose_positive
        addb #8
        stb CLIP_X
        lda #24
        suba CLIP_LEFT
        sta CLIP_WIDTH
        addb CLIP_WIDTH
        cmpb #120
        blo compose_clipped
        subb #120
        lda CLIP_WIDTH
        pshs b
        suba ,s+
        sta CLIP_WIDTH
compose_clipped
        tst CLIP_WIDTH
        lbeq compose_next
        tst COMP_FORCE
        bne compose_changed
        ldy COMP_CACHE
        lda 4,x
        cmpa ,y
        bne compose_changed
        lda 15,x
        cmpa 1,y
        lbeq compose_next
compose_changed
        lda 15,x
        beq compose_closed
        cmpa #12
        beq compose_closed
        tst COMP_PASS
        bne compose_shutter
        lda 4,x
        bne compose_visitor
        lda #13
compose_visitor
        sta COMP_LAYER
        clr COMP_TRANSPARENT
        bra compose_render
compose_shutter
        lda 15,x
        sta COMP_LAYER
        lda #1
        sta COMP_TRANSPARENT
compose_render
        lda #56
        tst COMP_TRANSPARENT
        beq compose_band_size
        lda #28
        ldb CLIP_WIDTH
        cmpb #24
        beq compose_band_size
        ; Clipped alpha rows measure up to 1,040 cycles: cap them at 24.
        lda #24
compose_band_size
        sta COMP_BAND_SIZE
        lda COMP_BAND
        adda #8
        sta COMP_START
        adda COMP_BAND_SIZE
        cmpa #120
        bls compose_band_end
        lda #120
compose_band_end
        sta COMP_END
        lbsr compose_sprite
        bra compose_band_done
compose_closed
        tst COMP_FORCE
        beq compose_restore_band
        ldy COMP_CACHE
        lda 4,x
        sta ,y
        lda 15,x
        sta 1,y
        lbra compose_next
compose_restore_band
        lda COMP_BAND
        adda #8
        sta COMP_START
        adda #56
        sta COMP_END
        lda #56
        sta COMP_BAND_SIZE
        lbsr compose_restore
compose_band_done
        lda COMP_BAND
        adda COMP_BAND_SIZE
        sta COMP_BAND
        cmpa #112
        blo compose_work_return
        clr COMP_BAND
        ldx DOOR_PTR
        lda 15,x
        beq compose_rendered
        cmpa #12
        beq compose_rendered
        tst COMP_PASS
        bne compose_rendered
        lda #1
        sta COMP_PASS
        lda 15,x
        cmpa #13
        bne compose_work_return
        tst 4,x
        bne compose_work_return
compose_rendered
        ldy COMP_CACHE
        lda 4,x
        sta ,y
        lda 15,x
        sta 1,y
        clr COMP_PASS
        inc COMP_DOOR_IDX
compose_work_return
        orcc #1
        rts
compose_next
        clr COMP_PASS
        clr COMP_BAND
        inc COMP_DOOR_IDX
        lbra compose_step
compose_complete
        andcc #$FE
        rts

; Intersect current slice with the slot's y64..175 rectangle.
compose_geometry
        lda COMP_START
        cmpa #8
        bhs geometry_start
        lda #8
geometry_start
        sta COMP_ROW
        ldb COMP_END
        cmpb #120
        blo geometry_end
        ldb #120
geometry_end
        stb COMP_ROWS
        subb COMP_ROW
        bls geometry_empty
        stb COMP_ROWS
        lda COMP_ROW
        adda #56
        ldb #128
        mul
        addd #$2000
        addb CLIP_X
        adca #0
        std COMP_DST
        andcc #$FE
        rts
geometry_empty
        orcc #1
        rts
compose_sprite
        lbsr compose_geometry
        lbcs sprite_done
        lda COMP_LAYER
        ldb #8
        mul
        ldx #PHASE2_SPRITE_TABLE
        leax d,x
        lda ,x
        sta GIME_PAR+5
        ldd 1,x
        std COMP_SRC
        lda COMP_ROW
        suba #8
        ldb #24
        mul
        addd COMP_SRC
        addb CLIP_LEFT
        adca #0
        tfr d,u
        ldx COMP_DST
        tst COMP_TRANSPARENT
        beq sprite_row
        lda COMP_LAYER
        ldb #112
        mul
        addd #ALPHA_MASK_TABLE
        addb COMP_ROW
        adca #0
        subd #8
        std COMP_MASK_PTR
sprite_row
        pshs u,x
        tst COMP_TRANSPARENT
        bne sprite_transparent
        lbsr copy_clipped_row
        bra sprite_row_done
sprite_transparent
        lda CLIP_WIDTH
        cmpa #24
        bne sprite_alpha_clipped
        ldy COMP_MASK_PTR
        ldb ,y
        lslb
        ldy #ALPHA_ROUTINE_TABLE
        jsr [b,y]
        bra sprite_row_done
sprite_alpha_clipped
        lda CLIP_WIDTH
        sta COMP_TEMP
sprite_alpha_byte
        lda ,u+
        beq sprite_alpha_next
        bita #$F0
        beq sprite_alpha_low
        bita #$0F
        beq sprite_alpha_high
sprite_alpha_store
        sta ,x
sprite_alpha_next
        leax 1,x
        dec COMP_TEMP
        bne sprite_alpha_byte
        bra sprite_row_done
sprite_alpha_low
        ldb ,x
        andb #$F0
        bra sprite_alpha_merge
sprite_alpha_high
        ldb ,x
        andb #$0F
sprite_alpha_merge
        pshs b
        ora ,s+
        bra sprite_alpha_store
sprite_row_done
        puls u,x
        leau 24,u
        leax 128,x
        tst COMP_TRANSPARENT
        beq sprite_mask_done
        ldd COMP_MASK_PTR
        addd #1
        std COMP_MASK_PTR
sprite_mask_done
        dec COMP_ROWS
        bne sprite_row
sprite_done
        rts
compose_restore
        lbsr compose_geometry
        bcs restore_done
        lda COMP_ROW
        ldb #5
        mul
        addd #row_table
        std COMP_RESTORE_PTR
restore_row
        ldx COMP_RESTORE_PTR
        leax 5,x
        stx COMP_RESTORE_PTR
        leax -5,x
        lda ,x
        sta GIME_PAR+5
        ldd 1,x
        addd DRAW_SCROLL
        addb CLIP_X
        adca #0
        subd #8
        tfr d,u
        ldx COMP_DST
        lbsr copy_clipped_row
        ldd COMP_DST
        addd #128
        std COMP_DST
        inc COMP_ROW
        dec COMP_ROWS
        bne restore_row
restore_done
        rts
; Generated fall-through word copies, selected by the exact clipped width.
        include "phase2_copy.inc"
