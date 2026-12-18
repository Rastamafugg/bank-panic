; Fixed resident trampoline always restores PAR7 before core/IRQ-facing helpers.
phase3_refresh
        lbsr input_scan
        ifdef PHASE6
        tst P6_CARD
        bne p6_call
        tst P6_DEMO
        bne p6_call
        lda GAME_STATE
        cmpa #5
        bne p6_play
p6_call
        lda #15
        sta GIME_PAR+4
        lda #$34
        sta GIME_PAR+7
        jsr $8003
        lda #CORE_PAGE
        sta GIME_PAR+7
        lda #22
        sta GIME_PAR+4
        bcc p6_play
        rts
p6_play
        endc
        lda LIFECYCLE_PAINT
        cmpa #3
        beq phase3_no_tick
        clr P3_GAME_HEAVY
        lda GAME_STATE
        pshs a
        lda #$34
        sta GIME_PAR+7
        jsr GAME_UPDATE
        lda #CORE_PAGE
        sta GIME_PAR+7
        jsr PHASE3_UPDATE_FUSE
        ; State transitions can award round bonuses; paint on the next slice.
        lda GAME_STATE
        cmpa ,s+
        lbne phase3_return
        ; Stationary state events own their refresh. The bounded column streamer
        ; continues at its selected VBLANK cadence during live encounter work.
        tst P3_GAME_HEAVY
        beq phase3_no_tick
        tst P3_HUD_READY
        beq phase3_heavy_stationary
        tst SCROLL_REMAINING
        bne phase3_no_tick
        lda INPUT_HELD
        anda #3
        cmpa #1
        beq phase3_no_tick
        cmpa #2
        beq phase3_no_tick
        lda INPUT_MOVE_PENDING
        cmpa #1
        beq phase3_no_tick
        cmpa #2
        beq phase3_no_tick
phase3_heavy_stationary
        tst COMP_STAGE
        bne phase3_return
        ; Preserve the busy-compositor timer contract while admission waits.
        lda #5
        sta COMP_STAGE
        bra phase3_return
; Core owns chrome restoration; fixed resident code owns the strip row table.
phase3_no_tick
        lbsr map_back
        lda LIFECYCLE_PAINT
        cmpa #3
        bne phase3_lifecycle_core
        ldd LIFECYCLE_TILE
        cmpd #224
        blo phase3_lifecycle_core
        cmpd #230
        bhs phase3_lifecycle_core
        cmpd #224
        bne phase3_restore_rows
        ldx #row_table
        stx ROW_TABLE_PTR
phase3_restore_rows
        ldd SCROLL_BYTE
        std DRAW_SCROLL
        ifdef PHASE5
        lda #27
        else
        lda #28
        endc
        ldb LIFECYCLE_TILE+1
        cmpb #229
        bne phase3_restore_count
        ifdef PHASE5
        lda #25
        else
        lda #20
        endc
phase3_restore_count
        sta ROWS_LEFT
        lbsr draw_rows
        inc LIFECYCLE_TILE+1
        lda LIFECYCLE_TILE+1
        cmpa #230
        blo phase3_return
        ldd SCROLL_BYTE
        tst BACK_OWNER
        bne phase3_restore_owner_b
        std OWNER_SCROLL_A
        bra phase3_return
phase3_restore_owner_b
        std OWNER_SCROLL_B
        bra phase3_return
phase3_lifecycle_core
        jsr LIFECYCLE_REFRESH
        bcs phase3_return
        lbsr p3_scroll_refresh
        bcs phase3_return
        tst COMP_STAGE
        bne phase3_regular_slice
        lda GAME_TICK+1
        anda #3
        bne phase3_regular_slice
        jsr PHASE3_POSTER_RENDER
        jsr PHASE3_FEEDBACK
        bra phase3_return
phase3_regular_slice
        lbsr phase2_refresh
        ; Single framebuffer: reapply paper after every stationary door band.
        ; Idle-only painting lets the next opaque visitor band erase it.
        tst SCROLL_REMAINING
        bne phase3_return
        jsr PHASE3_POSTER_RENDER
phase3_return
        rts

; Startup-only expansion. Three complete poses fit in each derived RAM page.
; Pass two reclaims $14/$15/$17..$1A; $16 remains the effects owner.
phase3_expand_sprites
        ifdef PHASE5
        include "phase5_expand.s"
        else
        clr GIME_PAR+1
        clr P3_EXPAND_INDEX
phase3_expand_pose
        lda P3_EXPAND_INDEX
        sta COMP_LAYER
        cmpa #63
        blo phase3_expand_packed
        sta P3_CHAIN
        lda #1
        sta P3_CHAIN_COUNT
        bra phase3_expand_begin
phase3_expand_packed
        lbsr phase3_build_chain
phase3_expand_begin
        clr P3_ROW
phase3_expand_row
        lbsr phase3_reconstruct_row
        lda P3_EXPAND_INDEX
        ldb #3
        mul
        ldx #PHASE3_EXPANDED_TABLE
        leax d,x
        lda ,x
        sta GIME_PAR+5
        ldd 1,x
        std P3_DEST
        lda P3_ROW
        ldb #24
        mul
        addd P3_DEST
        tfr d,x
        ldu #SPRITE_ROW_BUFFER
        lda #24
        sta CLIP_WIDTH
        lbsr copy_clipped_row
        inc P3_ROW
        lda P3_ROW
        cmpa #112
        blo phase3_expand_row
        inc P3_EXPAND_INDEX
        lda P3_EXPAND_INDEX
        cmpa #PHASE3_SPRITE_COUNT
        blo phase3_expand_pose
        lbsr p3_build_alpha_masks
        ; Packed page $16 has no readers after all caches are expanded.
        ; The boot-only framebuffer staging stream becomes immutable effects.
        lda #0
        sta GIME_PAR+5
        lda #$16
        sta GIME_PAR+1
        ldu #$A000
        ldx #$2000
phase3_relocate_effects
        pulu d,y
        std ,x
        sty 2,x
        leax 4,x
        cmpx #$4000
        blo phase3_relocate_effects
        lda #$16
        sta GIME_PAR+4
        lda #PHASE3_HUD_BOOT_PAGE
        sta GIME_PAR+5
        ldu #PHASE3_HUD_BOOT_ADDR
        ldx #PHASE3_HUD_TABLE
phase3_relocate_hud
        ldd ,u++
        std ,x++
        cmpx #PHASE3_HUD_TABLE+PHASE3_HUD_TABLE_BYTES
        blo phase3_relocate_hud
        endc
        lbsr phase3_bake_tellers
        lbra PHASE3_BAKE_POSTERS

; Startup only: copy each immutable HUD row before mapping the strip page.
; Door 1 also occurs in the 112-byte repeat beyond the circular 432 bytes.
phase3_bake_tellers
        clr P3_ROW
phase3_bake_row
        ldx #PHASE3_HUD_TABLE+PHASE3_HUD_COUNTER_TELLER*8
        lda ,x
        sta GIME_PAR+5
        ldu 1,x
        lda P3_ROW
        ldb #24
        mul
        leau d,u
        ldx #SPRITE_ROW_BUFFER
        lda #24
        sta CLIP_WIDTH
        lbsr copy_clipped_row
        lda P3_ROW
        adda #120
        ldb #5
        mul
        ldx #row_table
        leax d,x
        lda ,x
        sta GIME_PAR+5
        ldy 1,x
        sty P3_DEST
        leax 36,y
        ldu #SPRITE_ROW_BUFFER
        lbsr copy_clipped_row
        ldy P3_DEST
        leax 144,y
        lbsr copy_clipped_row
        ldy P3_DEST
        leax 252,y
        lbsr copy_clipped_row
        ldy P3_DEST
        leax 360,y
        lbsr copy_clipped_row
        ldy P3_DEST
        leax 468,y
        lbsr copy_clipped_row
        inc P3_ROW
        lda P3_ROW
        cmpa #32
        blo phase3_bake_row
        rts

        ifndef PHASE5
phase3_build_chain
        lda COMP_LAYER
        sta P3_POSE
        clr P3_CHAIN_COUNT
        ldy #P3_CHAIN
phase3_chain
        lda P3_POSE
        sta ,y+
        inc P3_CHAIN_COUNT
        ldb #2
        mul
        ldx #PHASE3_SPRITE_BASE_IDS
        ldd d,x
        cmpd #$FFFF
        beq phase3_chain_done
        stb P3_POSE
        bra phase3_chain
phase3_chain_done
        rts

phase3_reconstruct_row
        lda P3_EXPAND_INDEX
        cmpa #63
        blo phase3_reconstruct_packed
        ldb #2
        mul
        ldx #PHASE3_SPRITE_BASE_IDS
        ldd d,x
        tfr b,a
        ldb #3
        mul
        ldx #PHASE3_EXPANDED_TABLE
        leax d,x
        lda ,x
        sta GIME_PAR+5
        ldd 1,x
        std P3_DEST
        lda P3_ROW
        ldb #24
        mul
        addd P3_DEST
        tfr d,u
        ldx #SPRITE_ROW_BUFFER
        lda #24
        sta CLIP_WIDTH
        lbsr copy_clipped_row
        bra phase3_reconstruct_patches
phase3_reconstruct_packed
        ldx #SPRITE_ROW_BUFFER
        ldb #24
phase3_clear_row
        clr ,x+
        decb
        bne phase3_clear_row
phase3_reconstruct_patches
        lda P3_CHAIN_COUNT
        sta P3_PATCH
phase3_patch
        dec P3_PATCH
        ldb P3_PATCH
        ldx #P3_CHAIN
        lda b,x
        ldb #8
        mul
        ldx #PHASE3_SPRITE_TABLE
        leax d,x
        lda P3_ROW
        suba 4,x
        bmi phase3_patch_next
        cmpa 6,x
        bhs phase3_patch_next
        ldb 7,x
        bitb #$08
        bne phase3_mirror_row
        ldb 5,x
        mul
        addd 1,x
        tfr d,u
        lda ,x
        sta GIME_PAR+5
        lda 5,x
        sta P3_WIDTH
        ldb 3,x
        ldx #SPRITE_ROW_BUFFER
        leax b,x
        lda P3_WIDTH
        sta CLIP_WIDTH
phase3_xor_row
        lda ,u+
        eora ,x
        sta ,x+
        dec P3_WIDTH
        bne phase3_xor_row
phase3_patch_next
        tst P3_PATCH
        bne phase3_patch
        rts

; Startup only, IRQs masked. X offset is a symmetric byte inset; width is zero.
phase3_mirror_row
        ldb 3,x
        lda #12
        suba 3,x
        sta P3_WIDTH
        ldx #SPRITE_ROW_BUFFER
        leax b,x
        negb
        ldu #SPRITE_ROW_BUFFER+24
        leau b,u
phase3_mirror_pair
        lda ,x
        lbsr phase3_swap_nibbles
        pshs a
        lda ,-u
        lbsr phase3_swap_nibbles
        sta ,x+
        puls a
        sta ,u
        dec P3_WIDTH
        bne phase3_mirror_pair
        bra phase3_patch_next
phase3_swap_nibbles
        tfr a,b
        lsra
        lsra
        lsra
        lsra
        lslb
        lslb
        lslb
        lslb
        pshs b
        ora ,s+
        rts

        endc
; Active rendering reads complete cache rows; all alpha applies to the final pose.
phase3_sprite
        lbsr compose_geometry
        lbcs phase3_sprite_done
        lda COMP_PASS
        cmpa #3
        lbeq phase3_atomic
        ldx #PHASE3_EXPANDED_TABLE
        lda COMP_PASS
        cmpa #2
        bne phase3_source_table
        ldx #PHASE3_MUZZLE_TABLE
phase3_source_table
        lda COMP_LAYER
        ldb #3
        mul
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
        lbne phase3_sprite_row
        lda CLIP_WIDTH
        cmpa #24
        bne phase3_clipped_setup
        ; Full-width opaque rows use one unrolled 24-byte copy.
        tfr x,d
        cmpb #232
        lbhi phase3_sprite_row
phase3_fast_row
        pulu d,y
        std ,x
        sty 2,x
        pulu d,y
        std 4,x
        sty 6,x
        pulu d,y
        std 8,x
        sty 10,x
        pulu d,y
        std 12,x
        sty 14,x
        pulu d,y
        std 16,x
        sty 18,x
        pulu d,y
        std 20,x
        sty 22,x
        leax 256,x
        cmpx #$4000
        blo phase3_fast_mapped
        leax -$2000,x
        inc GIME_PAR+1
phase3_fast_mapped
        dec COMP_ROWS
        lbne phase3_fast_row
        rts
; Select the generated exact-width word copier once, not once per row.
; It preserves U/X, so clipped opaque rows need no push/pop pair.
phase3_clipped_setup
        ldb CLIP_WIDTH
        lslb
        ldy #copy_width_table
        ldd b,y
        std P3_COPY
phase3_clipped_row
        lbsr p3_ring_copy
        leau 24,u
        lbsr p3_next_row
        dec COMP_ROWS
        bne phase3_clipped_row
        rts

phase3_sprite_row
        pshs u,x
        tst COMP_TRANSPARENT
        bne phase3_alpha_row
phase3_opaque_clipped
        lbsr p3_ring_copy
        bra phase3_row_done
phase3_alpha_row
        lda CLIP_WIDTH
        sta P3_WIDTH
phase3_alpha
        ldb ,u+
        beq phase3_alpha_next
        bitb #$F0
        beq phase3_alpha_low
        bitb #$0F
        beq phase3_alpha_high
        stb ,x
        bra phase3_alpha_next
phase3_alpha_low
        lda ,x
        anda #$F0
        bra phase3_alpha_merge
phase3_alpha_high
        lda ,x
        anda #$0F
phase3_alpha_merge
        pshs b
        ora ,s+
        sta ,x
phase3_alpha_next
        tfr x,d
        incb
        tfr d,x
        dec P3_WIDTH
        bne phase3_alpha
phase3_row_done
        puls u,x
        leau 24,u
        lbsr p3_next_row
        dec COMP_ROWS
        lbne phase3_sprite_row
phase3_sprite_done
        rts
; P3_CHAIN is startup scratch, private to this bounded live row compositor.
; Two mapped sources, a linear RAM merge, then one final clipped ring copy.
phase3_atomic
        ldx DOOR_PTR
        lda 4,x
        bne phase3_atomic_visitor
        lda #13
phase3_atomic_visitor
        ldb #3
        mul
        ldx #PHASE3_EXPANDED_TABLE
        leax d,x
        lda ,x
        sta P3_CHAIN
        ldd 1,x
        std COMP_SRC
        ldx DOOR_PTR
        lda 15,x
        ldb #112
        mul
        addb COMP_ROW
        adca #0
        subd #8
        lslb
        rola
        addd #P3_SHUTTER_SPANS
        std COMP_RESTORE_PTR
        ldx DOOR_PTR
        lda 15,x
        ldb #3
        mul
        ldx #PHASE3_EXPANDED_TABLE
        leax d,x
        lda ,x
        sta P3_CHAIN+3
        ldd 1,x
        std COMP_MASK_PTR
        lda COMP_ROW
        suba #8
        ldb #24
        mul
        pshs d
        addd COMP_SRC
        std COMP_SRC
        puls d
        addd COMP_MASK_PTR
        std COMP_MASK_PTR
        ldy #copy_width_table
        jsr PHASE3_ATOMIC_SETUP
        ifdef PHASE5
        ; Keep the shutter mapped across the band. PAR2 holds the visitor.
        lda GIME_PAR+2
        pshs a
        lda P3_CHAIN
        sta GIME_PAR+2
        lda P3_CHAIN+3
        sta GIME_PAR+5
        lda COMP_SRC
        suba #$60
        sta COMP_SRC
        endc
phase3_atomic_row
        ifdef PHASE5
        ; Bytes under the opaque suffix need no visitor copy.
        ldy COMP_RESTORE_PTR
        ldd ,y++
        sty COMP_RESTORE_PTR
        sta COMP_TEMP
        stb P3_CHAIN+8
        ldu COMP_SRC
        ldx #SPRITE_ROW_BUFFER
        lslb
        ldy #copy_width_table
        jsr [b,y]
        leau 24,u
        stu COMP_SRC
        ldu COMP_MASK_PTR
        lda COMP_TEMP
        ldb P3_CHAIN+8
        else
        lda P3_CHAIN
        sta GIME_PAR+5
        ldu COMP_SRC
        ldx #SPRITE_ROW_BUFFER
        pulu d,y
        std 0,x
        sty 2,x
        pulu d,y
        std 4,x
        sty 6,x
        pulu d,y
        std 8,x
        sty 10,x
        pulu d,y
        std 12,x
        sty 14,x
        pulu d,y
        std 16,x
        sty 18,x
        pulu d,y
        std 20,x
        sty 22,x
        stu COMP_SRC
        lda P3_CHAIN+3
        sta GIME_PAR+5
        ldu COMP_MASK_PTR
        ldy COMP_RESTORE_PTR
        ldd ,y++
        sty COMP_RESTORE_PTR
        sta COMP_TEMP
        stb P3_CHAIN+8
        endc
        leau a,u
        leax a,x
        subb COMP_TEMP
        lsrb
        stb COMP_TEMP
        beq phase3_atomic_suffix
        ldy #P3_ALPHA_MASK+128
phase3_atomic_pair
        ldd ,u++
        beq phase3_atomic_skip
        lda a,y
        anda ,x
        ora -2,u
        sta ,x
        tfr b,a
        lda a,y
        anda 1,x
        ora -1,u
        sta 1,x

phase3_atomic_skip
        leax 2,x
        dec COMP_TEMP
        bne phase3_atomic_pair
phase3_atomic_suffix
        lda #24
        suba P3_CHAIN+8
        sta COMP_TEMP
        beq phase3_atomic_publish
        tfr a,b
        lslb
        ldy #copy_width_table
        jsr [b,y]
        lda COMP_TEMP
        leau a,u
phase3_atomic_publish
        stu COMP_MASK_PTR
        jsr PHASE3_ATOMIC_COPY
        stx COMP_DST
        dec COMP_ROWS
        lbne phase3_atomic_row
        ifdef PHASE5
        puls a
        sta GIME_PAR+2
        endc
        rts
; Counter ownership is independent of visitor poses. Stationary changes restore
; sixteen rows per refresh; a complete repaint restores all visible bags.
phase3_counter_stage
        clr COUNTER_DEFER
        lbsr phase3_counter_pass
        lbcs phase2_return
        lbra phase2_hud
phase3_counter_pass
        tst COMP_FORCE
        beq phase3_counter_scan
        tst P3_HAS_BAGS
        bne phase3_counter_scan
        ldx #COUNTER_OWNER_A
        tst BACK_OWNER
        beq phase3_counter_clean_owner
        ldx #COUNTER_OWNER_B
phase3_counter_clean_owner
        ldb #12
        lda #1
phase3_counter_clean_fill
        sta ,x+
        decb
        bne phase3_counter_clean_fill
        lbra phase3_counter_done
phase3_counter_scan
        lda COUNTER_INDEX
        cmpa #12
        lbhs phase3_counter_done
        sta DOOR_INDEX
        ldb #24
        mul
        ldx #DOOR_RENDER_STATE
        leax d,x
        stx DOOR_PTR
        tst COMP_FORCE
        beq phase3_counter_geometry
        tst 7,x
        bne phase3_counter_geometry
        ldx #COUNTER_OWNER_A
        tst BACK_OWNER
        beq phase3_counter_empty_owner
        ldx #COUNTER_OWNER_B
phase3_counter_empty_owner
        ldb COUNTER_INDEX
        lda #1
        sta b,x
        lbra phase3_counter_next
phase3_counter_geometry
        ldd 20,x
        subd DRAW_SCROLL
        cmpd #$FFE8
        bge phase3_counter_normal
        addd #432
phase3_counter_normal
        std DOOR_X
        cmpd #112
        lbge phase3_counter_next
        clr CLIP_LEFT
        tsta
        bpl phase3_counter_positive
        negb
        stb CLIP_LEFT
        clrb
phase3_counter_positive
        addb #8
        stb CLIP_X
        lda #24
        suba CLIP_LEFT
        sta CLIP_WIDTH
        addb CLIP_WIDTH
        cmpb #120
        blo phase3_counter_clip
        subb #120
        lda CLIP_WIDTH
        pshs b
        suba ,s+
        sta CLIP_WIDTH
phase3_counter_clip
        lda #1
        tst 7,x
        beq phase3_counter_key
        lda #2
        ldb 22,x
        beq phase3_counter_key
        inca
        cmpb #6
        bls phase3_counter_key
        inca
phase3_counter_key
        sta COMP_POSE
        ldb COUNTER_INDEX
        ldx #COUNTER_OWNER_A
        tst BACK_OWNER
        beq phase3_counter_owner
        ldx #COUNTER_OWNER_B
phase3_counter_owner
        abx
        stx COMP_CACHE
        tst COMP_FORCE
        bne phase3_counter_dirty
        cmpa ,x
        lbeq phase3_counter_next
phase3_counter_dirty
        tst COMP_FORCE
        lbne phase3_counter_scroll
phase3_counter_restore
        tst COUNTER_DEFER
        lbne phase3_counter_yield
        lda COMP_BAND
        adda #120
        sta COMP_ROW
        lda #16
        sta COMP_ROWS
        lda COMP_BAND
        adda #176
        ldb #128
        mul
        addd #$2000
        addb CLIP_X
        adca #0
        lbsr p3_packed_ring
        tfr x,d
        std COMP_DST
        lda COMP_ROW
        ldb #5
        mul
        addd #row_table
        std COMP_RESTORE_PTR
        lbsr restore_row
phase3_counter_money
        ldx DOOR_PTR
        tst 7,x
        beq phase3_counter_band_done
        lda #184
        ldb 22,x
        cmpb #6
        bls phase3_counter_drop_low
        lda #176
        bra phase3_counter_drop_ready
phase3_counter_drop_low
        tstb
        beq phase3_counter_drop_ready
        lda #180
phase3_counter_drop_ready
        sta P3_TEMP
        lda COMP_BAND
        adda #176
        sta P3_ROW
        lda #16
        sta COMP_ROWS
        lda #8
        suba CLIP_LEFT
        ble phase3_counter_band_done
        cmpa CLIP_WIDTH
        bls phase3_counter_bag_width
        lda CLIP_WIDTH
phase3_counter_bag_width
        sta CLIP_WIDTH
phase3_counter_bag_loop
        lda P3_ROW
        suba P3_TEMP
        bmi phase3_counter_bag_next
        cmpa #24
        bhs phase3_counter_bag_next
        ldb #8
        mul
        ldx #PHASE3_HUD_TABLE+PHASE3_HUD_COUNTER_BAG*8
        addd 1,x
        tfr d,u
        lda ,x
        sta GIME_PAR+5
        ldb CLIP_LEFT
        leau b,u
        lda P3_ROW
        ldb #128
        mul
        addd #$2000
        addb CLIP_X
        adca #0
        lbsr p3_packed_ring
        lbsr p3_ring_copy
phase3_counter_bag_next
        inc P3_ROW
        dec COMP_ROWS
        bne phase3_counter_bag_loop
phase3_counter_band_done
        lda COMP_BAND
        bne phase3_counter_cached
        lda #16
        sta COMP_BAND
        orcc #1
        rts
phase3_counter_yield
        orcc #1
        rts
phase3_counter_cached
        ldx COMP_CACHE
        lda COMP_POSE
        sta ,x
        clr COMP_BAND
        inc COUNTER_INDEX
        orcc #1
        rts
; A fresh strip already contains the teller and clean bag background.
; Scan all visible deposits in one refresh; empty doors consume no refresh.
phase3_counter_scroll
        ldx DOOR_PTR
        tst 7,x
        bne phase3_counter_scroll_bag
        ldx COMP_CACHE
        lda #1
        sta ,x
        lbra phase3_counter_next
phase3_counter_scroll_bag
        tst COUNTER_DEFER
        lbne phase3_counter_yield
        lda #184
        ldb 22,x
        cmpb #6
        bls phase3_scroll_drop_low
        lda #176
        bra phase3_scroll_drop_ready
phase3_scroll_drop_low
        tstb
        beq phase3_scroll_drop_ready
        lda #180
phase3_scroll_drop_ready
        ldb #128
        mul
        addd #$2000
        addb CLIP_X
        adca #0
        lbsr p3_packed_ring
        tfr x,d
        std COMP_DST
        lda #8
        suba CLIP_LEFT
        lble phase3_scroll_cached
        cmpa CLIP_WIDTH
        bls phase3_scroll_width
        lda CLIP_WIDTH
phase3_scroll_width
        sta CLIP_WIDTH
        ldx #PHASE3_HUD_TABLE+PHASE3_HUD_COUNTER_BAG*8
        lda ,x
        sta GIME_PAR+5
        ldu 1,x
        ldb CLIP_LEFT
        leau b,u
        ldx COMP_DST
        lda #24
        sta COMP_ROWS
phase3_scroll_bag_row
        lbsr p3_ring_copy
phase3_scroll_bag_advance
        leau 8,u
        lbsr p3_next_row
        dec COMP_ROWS
        bne phase3_scroll_bag_row
phase3_scroll_cached
        ldx COMP_CACHE
        lda COMP_POSE
        sta ,x
        lbra phase3_counter_next

phase3_counter_next
        inc COUNTER_INDEX
        lbra phase3_counter_pass
phase3_counter_done
        lda #3
        sta COMP_STAGE
        andcc #$FE
        rts
        include "phase3_expanded.inc"
