; Carry holds the hallway compositor. Paint 64 tiles in the single HVEN owner.
lifecycle_refresh
        tst GAME_STATE
        bne lifecycle_screen
        lda LIFECYCLE_PAINT
        cmpa #3
        lbeq lifecycle_restore
        andcc #$FE
        rts
lifecycle_screen
lifecycle_screen_regular
        lda LIFECYCLE_PAINT
        cmpa #2
        lbhs lifecycle_screen_wait
        cmpa #1
        lbeq lifecycle_copy_front
        ldd LIFECYCLE_TILE
        cmpd #896
        lbhs lifecycle_painted
        lda GAME_STATE
        cmpa #6
        bne lifecycle_not_hero_map
        tst HERO_STAGE
        lbne lifecycle_hero_patch
        lda #PHASE3_SCREEN_PLAYER_HIT_WHOO
        bra lifecycle_map_ready
lifecycle_not_hero_map
        deca
        cmpa #3
        bne lifecycle_map_ready
        lda FAILURE_REASON
        cmpa #3
        bne lifecycle_hit_whoo
        lda #PHASE3_SCREEN_PLAYER_HIT_BOMB
        bra lifecycle_map_ready
lifecycle_hit_whoo
        lda #PHASE3_SCREEN_PLAYER_HIT
        ldb HIT_STAGE
        cmpb #3
        beq lifecycle_map_ready
        cmpb #2
        bne lifecycle_hit_not_belt
        lda #PHASE3_SCREEN_PLAYER_HIT_BELT
        bra lifecycle_map_ready
lifecycle_hit_not_belt
        lda #PHASE3_SCREEN_PLAYER_HIT_IMPACT
        tstb
        bne lifecycle_map_ready
        lda #PHASE3_SCREEN_PLAYER_HIT_WHOO
lifecycle_map_ready
        ldb #3
        mul
        ldx #PHASE3_SCREEN_MAP_TABLE
        leax d,x
        lda ,x
        sta P3_LC_PAGE
        ldd 1,x
        std P3_LC_MAP
        lda #2
        sta COMP_ROWS
        clr P3_LC_PATCH_MODE
        lda GAME_STATE
        cmpa #6
        beq lifecycle_tile
        cmpa #4
        bne lifecycle_tile
        tst HIT_STAGE
        beq lifecycle_tile
        lda FAILURE_REASON
        cmpa #3
        beq lifecycle_tile
lifecycle_patch_budget
        inc P3_LC_PATCH_MODE
        lda #3
        sta COMP_ROWS
lifecycle_tile
        ; One shared map pointer and destination calculation per 32-tile row.
        lda P3_LC_PAGE
        sta GIME_PAR+5
        ldd LIFECYCLE_TILE
        lsra
        rorb
        lsra
        rorb
        lsra
        rorb
        lsra
        rorb
        lsra
        rorb
        pshs b
        lslb
        addb ,s+
        clra
        addd P3_LC_MAP
        tfr d,x
        lda ,x
        ldu 1,x
        sta GIME_PAR+5
        ; Cache the 32 IDs on the IRQ-safe system stack before mapping pixels.
        leas -64,s
        tfr s,x
        lda #32
        sta P3_ROW
lifecycle_decode_run
        ldb ,u+
        clra
        tstb
        bpl lifecycle_decode_tile
        andb #$7F
        tfr b,a
        ldb ,u+
lifecycle_decode_tile
        std ,x++
        dec P3_ROW
        bne lifecycle_decode_run
        ldd LIFECYCLE_TILE
        lslb
        rola
        lslb
        rola
        lslb
        rola
        lslb
        rola
        lslb
        rola
        addd #$2000
        lbsr p3_packed_address
        tfr x,d
        std COMP_DST
        clr P3_TILE_COUNT
        lda GAME_STATE
        cmpa #1
        bne lifecycle_tile_mask_ready
        lda GAME_LIVES
        cmpa #3
        beq lifecycle_tile_mask_ready
        ldd LIFECYCLE_TILE
        cmpd #512
        blo lifecycle_tile_mask_ready
        cmpd #640
        bhs lifecycle_tile_mask_ready
        inc P3_TILE_COUNT
lifecycle_tile_mask_ready
        lda #32
        sta ROWS_LEFT
lifecycle_tile_column
        puls d
        std COPY_SRC
        tst P3_LC_PATCH_MODE
        beq lifecycle_full_column
lifecycle_patch_column
        lda ROWS_LEFT
        cmpa #22
        lbhi lifecycle_skip_column
        cmpa #10
        lbls lifecycle_skip_column
lifecycle_full_column
        ldd COPY_SRC
        lslb
        rola
        addd COPY_SRC
        ldx #PHASE3_SCREEN_TILE_TABLE
        leax d,x
        tst P3_TILE_COUNT
        beq lifecycle_tile_source
        ldb COMP_DST+1
        cmpb #24
        blo lifecycle_tile_source
        cmpb #104
        bhs lifecycle_tile_source
        ldx #PHASE3_HUD_TABLE+PHASE3_HUD_FONT_SPACE*8
lifecycle_tile_source
        lda ,x
        sta GIME_PAR+5
        ldu 1,x
        ldx COMP_DST
        pulu d,y
        std 0,x
        sty 2,x
        pulu d,y
        std 256,x
        sty 258,x
        pulu d,y
        std 512,x
        sty 514,x
        pulu d,y
        std 768,x
        sty 770,x
        pulu d,y
        std 1024,x
        sty 1026,x
        pulu d,y
        std 1280,x
        sty 1282,x
        pulu d,y
        std 1536,x
        sty 1538,x
        pulu d,y
        std 1792,x
        sty 1794,x
        leax 4,x
        stx COMP_DST
        bra lifecycle_column_done
lifecycle_skip_column
        ldd COMP_DST
        addd #4
        std COMP_DST
lifecycle_column_done
        dec ROWS_LEFT
        lbne lifecycle_tile_column
        ldd LIFECYCLE_TILE
        addd #32
        std LIFECYCLE_TILE
lifecycle_progress_done
        ldd LIFECYCLE_TILE
        lda GAME_STATE
        cmpa #6
        beq lifecycle_regular_end_check
        cmpa #4
        bne lifecycle_regular_end_check
        tst HIT_STAGE
        beq lifecycle_regular_end_check
        lda FAILURE_REASON
        cmpa #3
        beq lifecycle_regular_end_check
lifecycle_patch_end_check
        ldd LIFECYCLE_TILE
        cmpd #768
        lbhs lifecycle_values_done
lifecycle_regular_end_check
        ldd LIFECYCLE_TILE
        cmpd #896
        bhs lifecycle_tiles_done
        dec COMP_ROWS
        lbne lifecycle_tile
        lbra lifecycle_hold
lifecycle_tiles_done
        lda GAME_STATE
        ; The final full row and the first sparse HERO patch need separate slices.
        cmpa #6
        lbeq lifecycle_hold
        cmpa #5
        lbeq lifecycle_hold
        cmpa #1
        lbeq lifecycle_hold
        lbra lifecycle_painted

; Legacy paint-state recovery publishes the already complete single owner.
lifecycle_copy_front
        lbra lifecycle_values_done

lifecycle_screen_wait
        lda GAME_STATE
        cmpa #5
        lbeq lifecycle_gameover
        cmpa #4
        bne lifecycle_hold
        lda FAILURE_REASON
        cmpa #3
        beq lifecycle_hold
        lda HIT_STAGE
        lbeq lifecycle_bullets
        cmpa #3
        lbeq lifecycle_dizzy
lifecycle_hold
        orcc #1
        rts
lifecycle_painted
        lda GAME_STATE
        cmpa #6
        lbeq lifecycle_hero_patch
        cmpa #1
        bne lifecycle_hit_values
        ldd LIFECYCLE_TILE
        cmpd #897
        beq lifecycle_start_clear
        cmpd #898
        beq lifecycle_start_icons
        lbsr lifecycle_start_values
        bra lifecycle_start_next
lifecycle_start_clear
        lbsr lifecycle_life_icons
lifecycle_start_next
        ldd LIFECYCLE_TILE
        addd #1
        std LIFECYCLE_TILE
        lbra lifecycle_hold
lifecycle_start_icons
        lbsr lifecycle_draw_life_icons
        bra lifecycle_values_done
lifecycle_hit_values
        cmpa #5
        bne lifecycle_hit_card
        lbsr lifecycle_gameover_reveal
        bra lifecycle_values_done
lifecycle_hit_card
        ifdef PHASE5
        cmpa #2
        beq p5_bonus_tick
        cmpa #3
        bne lifecycle_values_done
p5_bonus_tick
        lda #10
        sta AUDIO_EVENT
        endc
lifecycle_values_done
        ldd #0
        std LIFECYCLE_TILE
        lda #2
        sta LIFECYCLE_PAINT
        inc FRAME_READY
        orcc #1
        rts
lifecycle_restore
        ldd LIFECYCLE_TILE
        bne lifecycle_restore_continue
        clr RING_HOFF
        clr ACTIVE_HOFF
        clr PENDING_HOFF
        clr RING_BYTE
        clr EDGE_PENDING
        clr SCROLL_PACE
        clr SCROLL_REMAINING
        clr P3_HUD_READY
        ldd #424
        tst VISITOR_TEST_MODE
        beq lifecycle_restore_scroll
        ldd #388
lifecycle_restore_scroll
        std SCROLL_BYTE
        std DRAW_SCROLL
        std FRONT_SCROLL
        ldd #0
lifecycle_restore_continue
        cmpd #230
        lbhs lifecycle_restored
        lda #14
        sta P3_TILE_COUNT
lifecycle_restore_row
        ldd LIFECYCLE_TILE
        tfr b,a
        lsra
        lsra
        lsra
        lsra
        lsra
        lsra
        adda #CHROME_STAGE_BASE
        sta GIME_PAR+5
        ldb LIFECYCLE_TILE+1
        andb #63
        lda #128
        mul
        addd #$A000
        tfr d,u
        lda LIFECYCLE_TILE+1
        cmpa #64
        blo lifecycle_restore_chrome_source
        cmpa #192
        bhs lifecycle_restore_chrome_source
        lda #$27
        sta GIME_PAR+5
        ldu #$BF80
lifecycle_restore_chrome_source
        lda LIFECYCLE_TILE+1
        ldb #128
        mul
        addd #$2000
        lbsr p3_packed_address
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
        pulu d,y
        std 24,x
        sty 26,x
        pulu d,y
        std 28,x
        sty 30,x
        pulu d,y
        std 32,x
        sty 34,x
        pulu d,y
        std 36,x
        sty 38,x
        pulu d,y
        std 40,x
        sty 42,x
        pulu d,y
        std 44,x
        sty 46,x
        pulu d,y
        std 48,x
        sty 50,x
        pulu d,y
        std 52,x
        sty 54,x
        pulu d,y
        std 56,x
        sty 58,x
        pulu d,y
        std 60,x
        sty 62,x
        pulu d,y
        std 64,x
        sty 66,x
        pulu d,y
        std 68,x
        sty 70,x
        pulu d,y
        std 72,x
        sty 74,x
        pulu d,y
        std 76,x
        sty 78,x
        pulu d,y
        std 80,x
        sty 82,x
        pulu d,y
        std 84,x
        sty 86,x
        pulu d,y
        std 88,x
        sty 90,x
        pulu d,y
        std 92,x
        sty 94,x
        pulu d,y
        std 96,x
        sty 98,x
        pulu d,y
        std 100,x
        sty 102,x
        pulu d,y
        std 104,x
        sty 106,x
        pulu d,y
        std 108,x
        sty 110,x
        pulu d,y
        std 112,x
        sty 114,x
        pulu d,y
        std 116,x
        sty 118,x
        pulu d,y
        std 120,x
        sty 122,x
        pulu d,y
        std 124,x
        sty 126,x
        lda LIFECYCLE_TILE+1
        cmpa #56
        blo lifecycle_restore_border_done
        cmpa #216
        bhs lifecycle_restore_border_done
        ldd #0
        std ,x
        std 2,x
        std 4,x
        std 6,x
        std 120,x
        std 122,x
        std 124,x
        std 126,x
lifecycle_restore_border_done
        leax 128,x
        ldy #16
        ldd #0
lifecycle_restore_hidden
        std ,x++
        std ,x++
        std ,x++
        std ,x++
        leay -1,y
        bne lifecycle_restore_hidden
        ldd LIFECYCLE_TILE
        addd #1
        std LIFECYCLE_TILE
        cmpd #224
        lbhs lifecycle_hold
        dec P3_TILE_COUNT
        lbne lifecycle_restore_row
        lbra lifecycle_hold
lifecycle_restored
        ldd #0
        std LIFECYCLE_TILE
        inc FRAME_READY
        ; HVEN uses one framebuffer owner; no second restore pass exists.
        clr LIFECYCLE_OWNER
        clr LIFECYCLE_PAINT
        ldx #COUNTER_OWNER_A
        lda #$FF
lifecycle_counter_cache
        sta ,x+
        cmpx #COUNTER_OWNER_B+24
        blo lifecycle_counter_cache
        ldx #CLOCK_CACHE_A
        ldb #8
lifecycle_clock_cache
        sta ,x+
        decb
        bne lifecycle_clock_cache
        ; Invalidate all door and HUD owner caches after the card.
        ldx #OWNER_DOOR_A
        lda #$FF
lifecycle_cache
        sta ,x+
        cmpx #HUD_DIRTY_A
        blo lifecycle_cache
        sta HUD3_EASY_CACHE_A
        sta HUD3_EASY_CACHE_B
        ldx #HUD3_SIDE_CACHE_A
        ldb #16
lifecycle_side_cache
        sta ,x+
        decb
        bne lifecycle_side_cache
        ldx #HUD3_FAIR_CACHE_A
        ldb #8
lifecycle_fair_cache
        sta ,x+
        decb
        bne lifecycle_fair_cache
        ldx #HUD3_CACHE_A
lifecycle_cache3
        sta ,x+
        cmpx #SPRITE_ROW_BUFFER
        blo lifecycle_cache3
        clr COMP_STAGE
        clr HUD_INDEX
        lbra lifecycle_hold


; Replace captured ROUND 01 and add a numeric lives readout on the start card.
lifecycle_start_values
        lda #104
        sta HUD_Y
        lda #72
        sta HUD_X
        lda GAME_ROUND
        lbsr lifecycle_number
lifecycle_start_lives
        lda #184
        sta HUD_Y
        lda #48
        sta HUD_X
        ldy #lifecycle_lives_text
        lda #6
        sta P3_LOOP
lifecycle_lives_label
        ldb ,y+
        pshs y
        lbsr lifecycle_font
        puls y
        dec P3_LOOP
        bne lifecycle_lives_label
        lda GAME_LIVES
        lbra lifecycle_number
lifecycle_number
        clrb
lifecycle_number_tens
        cmpa #10
        blo lifecycle_number_digits
        suba #10
        incb
        bra lifecycle_number_tens
lifecycle_number_digits
        pshs a
        addb #50
        lbsr lifecycle_font
        puls b
        addb #50
        lbra lifecycle_font
lifecycle_font
        clra
        lslb
        rola
        lslb
        rola
        lslb
        rola
        ldx #PHASE3_HUD_TABLE
        leax d,x
        lda ,x
        sta GIME_PAR+5
        ldu 1,x
        lda HUD_Y
        ldb #128
        mul
        addd #$2000
        addb HUD_X
        adca #0
        lbsr p3_packed_address
        ldb #8
lifecycle_font_row
        pshs b
        ldd ,u++
        std ,x
        ldd ,u++
        std 2,x
        leax 256,x
        puls b
        decb
        bne lifecycle_font_row
        lda HUD_X
        adda #4
        sta HUD_X
        rts
lifecycle_lives_text
        fcb 73,70,83,66,80,61

lifecycle_dizzy
        lda #48
        suba LIFECYCLE_TIMER
        clrb
lifecycle_dizzy_div
        cmpa #7
        blo lifecycle_dizzy_mod
        suba #7
        incb
        bra lifecycle_dizzy_div
lifecycle_dizzy_mod
        cmpb #3
        blo lifecycle_dizzy_frame
        subb #3
        bra lifecycle_dizzy_mod
lifecycle_dizzy_frame
        ldx #HIT_CACHE_A
        tst BACK_OWNER
        beq lifecycle_dizzy_owner
        leax 1,x
lifecycle_dizzy_owner
        incb
        cmpb ,x
        lbeq lifecycle_hold
        stb ,x
        decb
        addb #PHASE3_HUD_DIZZY_0
        lda #72
        sta HUD_X
        lda #128
        sta HUD_Y
        clra
        lslb
        rola
        lslb
        rola
        lslb
        rola
        ldx #PHASE3_HUD_TABLE
        leax d,x
        lda ,x
        sta GIME_PAR+5
        ldu 1,x
        ldd #$6048
        lbsr p3_packed_address
        ldb #16
lifecycle_dizzy_row
        pshs b
        ldd ,u++
        std ,x
        ldd ,u++
        std 2,x
        lbsr p3_next_row
        puls b
        decb
        bne lifecycle_dizzy_row
        inc FRAME_READY
        lbra lifecycle_hold

; Each owner restores all three small rectangles before painting the current
; flash. No pixels from a prior flash survive a buffer flip.
lifecycle_bullets
        lda #14
        suba LIFECYCLE_TIMER
        clrb
lifecycle_bullet_div
        cmpa #2
        blo lifecycle_bullet_index
        suba #2
        incb
        bra lifecycle_bullet_div
lifecycle_bullet_index
        cmpb #5
        bls lifecycle_bullet_valid
        ldb #5
lifecycle_bullet_valid
        ldy #HIT_CACHE_A
        tst BACK_OWNER
        beq lifecycle_bullet_owner
        leay 1,y
lifecycle_bullet_owner
        incb
        cmpb ,y
        lbeq lifecycle_hold
        stb ,y
        decb
        stb P3_PATCH
        clr P3_LOOP
lifecycle_bullet_patch
        lda P3_LOOP
        lsla
        adda #PHASE3_HUD_HIT_BULLET_0_RESTORE
        ldb P3_PATCH
        lsrb
        cmpb P3_LOOP
        bne lifecycle_bullet_clean
        ldb P3_PATCH
        bitb #1
        beq lifecycle_bullet_clean
        deca
lifecycle_bullet_clean
        ldb #8
        mul
        ldx #PHASE3_HUD_TABLE
        leax d,x
        lda ,x
        sta GIME_PAR+5
        ldu 1,x
        ldd #$4C30
        lbsr p3_packed_address
        lda P3_LOOP
        beq lifecycle_bullet_draw
        cmpa #1
        bne lifecycle_bullet_chest
        ldd #$4C44
        lbsr p3_packed_address
        bra lifecycle_bullet_draw
lifecycle_bullet_chest
        ldd #$5830
        lbsr p3_packed_address
lifecycle_bullet_draw
        ldb #16
lifecycle_bullet_row
        pshs b
        ldd ,u++
        std ,x
        ldd ,u++
        std 2,x
        ldd ,u++
        std 4,x
        ldd ,u++
        std 6,x
        lbsr p3_next_row
        puls b
        decb
        bne lifecycle_bullet_row
        inc P3_LOOP
        lda P3_LOOP
        cmpa #3
        blo lifecycle_bullet_patch
        inc FRAME_READY
        lbra lifecycle_hold

; Life heads are 16x24 pixels, 24 pixels apart. Three reproduce x104/128/152.
lifecycle_life_icons
        ldd #$6018
        lbsr p3_packed_address
        lda #32
        sta P3_ROW
lifecycle_icon_clear_row
        leay 80,x
        sty P3_DEST
        ldd #0
lifecycle_icon_clear_word
        ifdef PHASE5
        std ,x++
        std ,x++
        std ,x++
        endc
        std ,x++
        cmpx P3_DEST
        blo lifecycle_icon_clear_word
        leax -80,x
        lbsr p3_next_row
        dec P3_ROW
        bne lifecycle_icon_clear_row
        rts
lifecycle_draw_life_icons
        clr P3_TEMP
        lda #24
        sta P3_WIDTH
lifecycle_icons_common
        lda GAME_LIVES
        cmpa #6
        bls lifecycle_icon_count
        lda #6
lifecycle_icon_count
        sta P3_LOOP
        beq lifecycle_icons_done
        ldb #6
        mul
        lda #70
        pshs b
        suba ,s+
        sta HUD_X
lifecycle_icon_next
        ldx #PHASE3_HUD_TABLE+PHASE3_HUD_LIFE_ICON*8
        lda ,x
        sta GIME_PAR+5
        ldu 1,x
        lda P3_TEMP
        ldb #8
        mul
        leau d,u
        lda P3_TEMP
        adda #128
        ldb HUD_X
        lbsr p3_address
        lda P3_WIDTH
        sta P3_ROW
lifecycle_icon_row
        ldd ,u++
        std ,x
        ldd ,u++
        std 2,x
        ldd ,u++
        std 4,x
        ldd ,u++
        std 6,x
        lbsr p3_next_row
        dec P3_ROW
        bne lifecycle_icon_row
        lda HUD_X
        adda #12
        sta HUD_X
        dec P3_LOOP
        bne lifecycle_icon_next
lifecycle_icons_done
        rts

; Every owner gets the same reveal width; cap tiles stay at moving ribbon edges.
lifecycle_gameover
        inc GAMEOVER_TICK
        lda GAMEOVER_UNROLLED
        cmpa #2
        bne lifecycle_gameover_forward
        lda GAMEOVER_TICK
        anda #3
        bne lifecycle_gameover_reveal
        tst GAMEOVER_STEP
        beq lifecycle_gameover_reveal
        dec GAMEOVER_STEP
        bra lifecycle_gameover_reveal
lifecycle_gameover_forward
        lda GAMEOVER_STEP
        cmpa #6
        blo lifecycle_gameover_unroll
        tst GAMEOVER_UNROLLED
        lbne lifecycle_gameover_cycle
        lda GAMEOVER_TICK
        cmpa #26
        blo lifecycle_gameover_reveal
        inc GAMEOVER_UNROLLED
        clr GAMEOVER_TICK
        lbra lifecycle_gameover_owner
lifecycle_gameover_unroll
        lda GAMEOVER_TICK
        anda #3
        bne lifecycle_gameover_reveal
        inc GAMEOVER_STEP
lifecycle_gameover_reveal
        lda GAMEOVER_STEP
        ldb #4
        mul
        stb P3_WIDTH
        lda #24
        pshs b
        suba ,s+
        sta P3_POSE
        lda #24
        sta P3_ROW
        ldd #$4824
        lbsr p3_packed_address
        lda #PHASE3_GAMEOVER_BANNER_PAGE
        sta GIME_PAR+5
        ldu #PHASE3_GAMEOVER_BANNER_ADDR
lifecycle_ribbon_row
        pshs x
        ifdef PHASE5
        ldy #6
        else
        ldy #24
        endc
        ldd #$1111
lifecycle_ribbon_clear
        ifdef PHASE5
        std ,x++
        std ,x++
        std ,x++
        endc
        std ,x++
        leay -1,y
        bne lifecycle_ribbon_clear
        puls x
        pshs x,u
        lda P3_WIDTH
        beq lifecycle_ribbon_next
        ldb P3_POSE
        abx
        ; Four-byte left cap, central body, four-byte right cap.
        ldd ,u
        std ,x++
        ldd 2,u
        std ,x++
        ldb P3_POSE
        leau b,u
        leau 4,u
        lda P3_WIDTH
        lsla
        suba #8
        beq lifecycle_ribbon_right
        lsra
        tfr a,b
        clra
        tfr d,y
lifecycle_ribbon_body
        ldd ,u++
        std ,x++
        leay -1,y
        bne lifecycle_ribbon_body
lifecycle_ribbon_right
        ldu 2,s
        ldd 44,u
        std ,x++
        ldd 46,u
        std ,x
lifecycle_ribbon_next
        puls x,u
        leax 256,x
        cmpx #$4000
        blo lifecycle_ribbon_mapped
        leax -$2000,x
        inc GIME_PAR+1
lifecycle_ribbon_mapped
        leau 48,u
        dec P3_ROW
        lda P3_ROW
        cmpa #8
        bne lifecycle_ribbon_continue
        ldy #PHASE3_HUD_TABLE+PHASE3_HUD_GAME_OVER_BANNER_TAIL*8
        lda ,y
        sta GIME_PAR+5
        ldu 1,y
lifecycle_ribbon_continue
        tst P3_ROW
        lbne lifecycle_ribbon_row
        inc FRAME_READY
        lbra lifecycle_hold
lifecycle_gameover_cycle
        ; 16 refreshes per GREEN -> RED -> BLUE step.
        lda GAMEOVER_TICK
        anda #15
        bne lifecycle_gameover_owner
        inc GAMEOVER_COLOR
        lda GAMEOVER_COLOR
        cmpa #3
        blo lifecycle_gameover_owner
        clr GAMEOVER_COLOR
lifecycle_gameover_owner
        ldy #GAMEOVER_CACHE_A
        tst BACK_OWNER
        beq lifecycle_gameover_cache
        leay 1,y
lifecycle_gameover_cache
        lda GAMEOVER_COLOR
        inca
        cmpa ,y
        lbeq lifecycle_hold
        sta ,y
        ldy #PHASE3_GAMEOVER_COLOR_9+128
        cmpa #1
        beq lifecycle_gameover_color_ready
        ldy #PHASE3_GAMEOVER_COLOR_11+128
        cmpa #2
        beq lifecycle_gameover_color_ready
        ldy #PHASE3_GAMEOVER_COLOR_8+128
lifecycle_gameover_color_ready
        ldd #$4828
        lbsr p3_packed_address
        lda #16
        sta P3_ROW
lifecycle_gameover_color_row
        lda #40
        sta P3_COUNTER
lifecycle_gameover_color_byte
        ldb ,x
        eorb #$80
        ldb b,y
        stb ,x+
        dec P3_COUNTER
        bne lifecycle_gameover_color_byte
        leax -40,x
        lbsr p3_next_row
        dec P3_ROW
        bne lifecycle_gameover_color_row
        inc FRAME_READY
        lbra lifecycle_hold

; Sparse byte spans update only the center sheriff/banner. 20 spans per slice.
lifecycle_hero_patch
        ldd HERO_PATCH_PTR
        bne lifecycle_hero_resume
        lda HERO_STAGE
        ldb #3
        mul
        ldx #PHASE3_HERO_PATCH_TABLE
        leax d,x
        lda ,x
        sta HERO_PATCH_PAGE
        ldd 1,x
        std HERO_PATCH_PTR
lifecycle_hero_resume
        lda HERO_PATCH_PAGE
        sta GIME_PAR+5
        ldu HERO_PATCH_PTR
        lda #20
        sta P3_LOOP
lifecycle_hero_span
        lda ,u+
        cmpa #255
        beq lifecycle_hero_done
        ldb ,u+
        lbsr p3_address
        ldb ,u+
        stb P3_WIDTH
lifecycle_hero_byte
        lda ,u+
        sta ,x+
        dec P3_WIDTH
        bne lifecycle_hero_byte
        dec P3_LOOP
        bne lifecycle_hero_span
        stu HERO_PATCH_PTR
        lbra lifecycle_hold
lifecycle_hero_done
        ldd #0
        std HERO_PATCH_PTR
        lbra lifecycle_values_done

; One active bomb: update its closed-door cache and the displayed ring strip.
; Entering slivers read the same updated cache, including at the row wrap.
PHASE3_UPDATE_FUSE
        tst BOMB_DOOR
        bne phase3_fuse_active
        lda #255
        sta BOMB_CACHE_STEP
        rts
phase3_fuse_active
        tst GAME_STATE
        lbne phase3_fuse_done
        lda BOMB_DOOR
        deca
        ldb #24
        mul
        ldx #DOOR_STATE
        leax d,x
        lda 1,x
        cmpa #6
        lbne phase3_fuse_done
        lda BOMB_ANIM_TICK
        anda #7
        lbne phase3_fuse_done
        lda BOMB_ANIM_STEP
        cmpa BOMB_CACHE_STEP
        lbeq phase3_fuse_done
        sta BOMB_CACHE_STEP
        inc P3_GAME_HEAVY
        ldx #phase3_fuse_sequence
        lda a,x
        adda #PHASE3_HUD_BURNING_FUSE_0
        ldb #8
        mul
        ldx #PHASE3_HUD_TABLE
        leax d,x
        lda ,x
        sta GIME_PAR+5
        ldu 1,x
        ; Slot 32 lives at page $31:$B500, fuse inset (16px,8px).
        lda #BOMB_CACHE_PAGE
        sta GIME_PAR+1
        ldx #BOMB_CACHE_ADDR
        ldy #72
phase3_fuse_cache_row
        ldd ,u++
        std ,x
        ldd ,u++
        std 2,x
        leax 24,x
        leay -1,y
        bne phase3_fuse_cache_row
        ; Displayed camera coordinates. Clip the four-byte strip to x8..119.
        lda BOMB_DOOR
        deca
        ldb #36
        mul
        subd FRONT_SCROLL
        addd #8+BOMB_FUSE_X_BYTES
        cmpd #$FFE0
        bge phase3_fuse_normal
        addd #432
phase3_fuse_normal
        cmpd #5
        lblt phase3_fuse_done
        cmpd #120
        lbge phase3_fuse_done
        clr P3_TEMP
        lda #4
        sta CLIP_WIDTH
        cmpb #8
        bhs phase3_fuse_clip_right
        lda #8
        pshs b
        suba ,s+
        sta P3_TEMP
        lda #4
        suba P3_TEMP
        sta CLIP_WIDTH
        ldb #8
phase3_fuse_clip_right
        cmpb #116
        bls phase3_fuse_clip_done
        lda #120
        pshs b
        suba ,s+
        sta CLIP_WIDTH
phase3_fuse_clip_done
        stb CLIP_X
        lda #72
        sta P3_ROW
        ldx #PHASE3_HUD_TABLE
        lda BOMB_ANIM_STEP
        ldy #phase3_fuse_sequence
        lda a,y
        adda #PHASE3_HUD_BURNING_FUSE_0
        ldb #8
        mul
        leax d,x
        lda ,x
        sta GIME_PAR+5
        ldu 1,x
        lda #72
        ldb CLIP_X
        addb RING_BYTE
        lbsr p3_address
        lda CLIP_WIDTH
        cmpa #4
        bne phase3_fuse_ring_row
phase3_fuse_full_row
        ldd ,u++
        std ,x
        tfr x,d
        cmpb #254
        bne phase3_fuse_full_nowrap
        clrb
        tfr d,y
        ldd ,u++
        std ,y
        bra phase3_fuse_full_next
phase3_fuse_full_nowrap
        ldd ,u++
        std 2,x
phase3_fuse_full_next
        lbsr p3_next_row
        dec P3_ROW
        bne phase3_fuse_full_row
        rts
phase3_fuse_ring_row
        pshs x,u
        ldb P3_TEMP
        leau b,u
        lda CLIP_WIDTH
        sta P3_WIDTH
phase3_fuse_ring_byte
        lda ,u+
        sta ,x
        tfr x,d
        incb
        tfr d,x
        dec P3_WIDTH
        bne phase3_fuse_ring_byte
        puls x,u
        leau 4,u
        lbsr p3_next_row
        dec P3_ROW
        bne phase3_fuse_ring_row
phase3_fuse_done
        rts
        include "phase3_fuse_sequence.inc"


; Authentic 16x32 wanted portrait and ROM-font door number on a departing male back.
PHASE3_POSTER_RENDER
        tst GAME_STATE
        lbne phase3_poster_done
        tst LIFECYCLE_PAINT
        lbne phase3_poster_done
        lda ACTIVE_DOOR_BASE
        sta POSTER_RENDER_INDEX
        lda #3
        sta P3_COUNTER
phase3_poster_scan
        lda POSTER_RENDER_INDEX
        ldb #24
        mul
        ldx #DOOR_STATE
        leax d,x
        tst 8,x
        lbne phase3_poster_next
        lda 1,x
        cmpa #2
        lbne phase3_poster_next
        lda 5,x
        cmpa #5
        lbne phase3_poster_next
        lda 23,x
        lbeq phase3_poster_next
        sta POSTER_RENDER_NUMBER
        ; Native departure hold: 8 top rows, 16 middle rows, then all 32.
        lda #8
        ldb 6,x
        cmpb #24
        bhi phase3_poster_rows
        lsla
        cmpb #16
        bhi phase3_poster_rows
        lsla
phase3_poster_rows
        sta P3_ROW
        ldd 20,x
        subd SCROLL_BYTE
        addd #16
        cmpd #$FFE0
        bge phase3_poster_normal
        addd #432
phase3_poster_normal
        cmpd #8
        lblt phase3_poster_next
        cmpd #112
        lbgt phase3_poster_next
        addb RING_BYTE
        lda #96
        lbsr p3_address
        lda POSTER_RENDER_NUMBER
        deca
        clrb
        addd #PHASE3_POSTER_CACHE_ADDR
        tfr d,u
        lda #PHASE3_POSTER_CACHE_PAGE
        sta GIME_PAR+5
        lbsr PHASE3_COPY_PAPER
phase3_poster_next
        inc POSTER_RENDER_INDEX
        lda POSTER_RENDER_INDEX
        cmpa #12
        blo phase3_poster_no_wrap
        clr POSTER_RENDER_INDEX
phase3_poster_no_wrap
        dec P3_COUNTER
        lbne phase3_poster_scan
phase3_poster_done
        rts

; Shared clipped eight-byte paper rows. X/U advance; all columns wrap.
PHASE3_COPY_PAPER
phase3_poster_paper
        tfr x,d
        cmpb #248
        bls phase3_poster_linear
        pshs x
        lda #8
        sta P3_WIDTH
phase3_poster_wrap_byte
        lda ,u+
        sta ,x
        tfr x,d
        incb
        tfr d,x
        dec P3_WIDTH
        bne phase3_poster_wrap_byte
        puls x
        bra phase3_poster_advance
phase3_poster_linear
        pulu d,y
        std ,x
        sty 2,x
        pulu d,y
        std 4,x
        sty 6,x
phase3_poster_advance
        lbsr p3_next_row
        dec P3_ROW
        bne phase3_poster_paper
        rts
